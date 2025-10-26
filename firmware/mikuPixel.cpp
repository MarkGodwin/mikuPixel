#include "mikuPixel.h"
#include "pico/sem.h"
#include "pico/flash.h"
#include "pico/bootrom.h"
#include "pico/async_context_poll.h"
#include "hardware/dma.h"
#include "hardware/flash.h"
#include "hardware/watchdog.h"
#include "neopixel.pio.h"
#include <string.h>
#include <memory>

#include "NeoPixelBuffer.h"
#include "MikuSignatureSmall.h"
#include <stdlib.h>
#include "deviceConfig.h"
#include "serviceControl.h"
#include "AnimationRunner.h"
#include "animations/PixelMapperAnimation.h"
#include "animations/SolidColourAnimation.h"
#include "MikuLight.h"


#define PIN_PLUS 1
#define PIN_MINUS 2
#define DMA_CHANNEL 0
#define PIXEL_PIN 14


// How much flash memory to use to store wifi/mqtt config and LED settings. Beware changing these as it will corrupt the block storage
#define STORAGE_SECTORS 32
// Max 2 blocks stored in every sector. Aligning these will help with recovering deleted sectors
#define STORAGE_BLOCK_SIZE 2044

static async_context_poll_t my_async_context;

async_context_t *async_context = nullptr;


void doPollingSleep(uint ms)
{
    async_context_poll(async_context);
    async_context_wait_for_work_ms(async_context, ms);
    // We're using background IRQ callbacks from LWIP, so we can just sleep peacfully...

}

const bool checkConfig(
    std::shared_ptr<DeviceConfig> config);

bool checkButtonHeld(int inputPin);

char macAddress[13];

int main()
{
#ifndef NDEBUG
    stdio_init_all();
    setvbuf(stdout, NULL, _IONBF, 0);
#endif

    async_context_poll_init_with_defaults(&my_async_context);
    async_context = &my_async_context.core;

    // Set up pins for the hard buttons
    gpio_init(PIN_PLUS);
    gpio_set_dir(PIN_PLUS, GPIO_IN);
    gpio_set_pulls(PIN_PLUS, true, false);
    gpio_init(PIN_MINUS);
    gpio_set_dir(PIN_MINUS, GPIO_IN);
    gpio_set_pulls(PIN_MINUS, true, false);

    auto neopixels = std::make_unique<NeoPixelBuffer>(DMA_CHANNEL, DMA_IRQ_0, pio0, 0, PIXEL_PIN, PIXEL_COUNT);

    auto animationRunner = std::make_shared<AnimationRunner>(std::move(neopixels));

    // Turn of all pixels initially
    animationRunner->SetAnimation(std::make_unique<PixelMapperAnimation>(PIXEL_COUNT, 10));
    animationRunner->Start();

    sleep_ms(2000); // Wait for USB serial to connect

    // Store flash settings at the very top of Flash memory
    // ALL STORED DATA WILL BE LOST IF THESE ARE CHANGED
    const uint32_t StorageSize = STORAGE_SECTORS * FLASH_SECTOR_SIZE;

    auto config = std::make_shared<DeviceConfig>(StorageSize, STORAGE_BLOCK_SIZE);
    //if(!checkConfig(config))
    //{
    //    DBG_PUT("Wifi configuration corrupt.");
    //    return -1;
    //}

    DBG_PUT("Starting MikuLight...\n");

    auto mikuLight = std::make_shared<MikuLight>(config, animationRunner);

    mikuLight->LoadConfig();

    //animationRunner->SetAnimation(std::make_unique<PixelMapperAnimation>(PIXEL_COUNT, 4));

    const auto &animations = mikuLight->GetAvailableAnimations();

    // Pointless startup cycle, to give me enough time to start putty
    auto plusPushed = false;
    auto minusPushed = false;
    auto animationIndex = 0;
    while(true)
    {
        doPollingSleep(100);
        
        if(!gpio_get(PIN_PLUS))
        {
            if(!plusPushed)
            {
                plusPushed = true;
                DBG_PUT("Plus pushed\n");
                animationIndex = (animationIndex + 1) % animations.size();
                mikuLight->StartAnimation(animationIndex);
            }

        }
        else
        {
            plusPushed = false;
        }

        if(!gpio_get(PIN_MINUS) && !plusPushed)
        {
            if(!minusPushed)
            {
                minusPushed = true;
                DBG_PUT("Minus pushed\n");
                animationIndex = (animationIndex + animations.size() - 1) % animations.size();
                mikuLight->StartAnimation(animationIndex);
            }

        }
        else
        {
            minusPushed = false;
        }
    }
}

bool checkButtonHeld(int inputPin)
{
    int a = 0;
    for(a = 0; !gpio_get(inputPin) && a < 100; a++)
    {
        doPollingSleep(50);
    }
    return a == 100;
}

const bool checkConfig(
    std::shared_ptr<DeviceConfig> config)
{
    DBG_PUT("Checking Device config...");
    
    auto needReset = config->GetLightConfig() == nullptr;
    if(needReset)
        DBG_PUT("Light Config not found.");
    else
    {
        needReset = checkButtonHeld(PIN_PLUS ) && checkButtonHeld(PIN_MINUS);
    }

    if(needReset)
    {
        DBG_PUT("Resetting all settings!");
        config->HardReset();
    }
    return true;
}

/*
void runServiceMode(
    std::shared_ptr<WebServer> webServer,
    std::shared_ptr<DeviceConfig> config,
    std::shared_ptr<WifiConnection> wifiConnection,
    std::shared_ptr<AnimationRunner> animationRunner,
    std::shared_ptr<ServiceControl> service)
{
    uint8_t mac[6] = {};
    cyw43_wifi_get_mac(&cyw43_state, CYW43_ITF_STA, mac);
    sprintf(macAddress, "%02x%02x%02x%02x%02x%02x", mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
    DBG_PRINT("MAC Address: %s\n", macAddress);

    auto onlineTopic = string_format("miku/%s/status", macAddress);
    auto mqttClient = std::make_shared<MqttClient>(config, wifiConnection, onlineTopic.c_str(), "online", "offline");

    mqttClient->Start();

    auto mikuLight = std::make_shared<MikuLight>(config, animationRunner, mqttClient);


    // Subscribe by wildcard to reduce overhead
    auto cmdTopic = string_format("miku/%s/+/cmd", macAddress);
    mqttClient->SubscribeTopic(cmdTopic.c_str());
    
    DBG_PUT("Starting the Service Status Controller...");
    ServiceStatus statusApi(webServer, mqttClient, false);
    DBG_PUT("Starting the Patterns List...");
    PatternList patterns(webServer, config, animationRunner);

    DBG_PUT("Starting the Light Controller...");
    LightController lightController(mikuLight, webServer, mqttClient);

    ScheduledTimer republishTimer([&mikuLight, &config, &mqttClient] () {
        // Try to republish discovery information for one device
        // It should be safe to access the collections from this callback.
        DoPublish(mikuLight.get(), config.get(), mqttClient.get());
        return 0;
    }, 0);

    auto mqttConnected = false;

    auto asyncContext = cyw43_arch_async_context();

    DBG_PUT("Entering main loop...");
    bool resetPushed = false;
    while(!service->IsStopRequested()) {

        doPollingSleep(250);

        // Lazy man's notification of MQTT reconnection outside of an IRQ callback
        if(!mqttConnected)
        {
            if(mqttClient->IsConnected())
            {
                mqttConnected = true;
                republishTimer.ResetTimer(250);
            }
        }
        else if(!mqttClient->IsConnected())
        {
            republishTimer.ResetTimer(0);
            mqttConnected = false;
        }

        if(!gpio_get(PIN_RESET))
        {
            if(resetPushed)
            {
                DBG_PUT("Reset pushed!");
                service->StopService(false);
            }
            resetPushed = true;
        }
        else
        {
            resetPushed = false;
        }
        if(!gpio_get(PIN_WIFI))
        {
            // TODO: Reset WiFi or something in this case?
            DBG_PUT("WIFI pushed");
        }

    }

    republishTimer.ResetTimer(0);

    DBG_PUT("Waiting for the animation to end...");
    animationRunner->Shutdown();


    //DBG_PUT("Saving any unsaved state.\n");
    //remotes->SaveRemoteState();
    //blinds->SaveBlindState(true);

}
}
    */