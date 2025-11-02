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

#include "PixelPioProgram.h"
#include "NeoPixelBuffer.h"
#include "DmaIrqManager.h"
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
#define PIXEL_PIN 14
#define AUX1_PIXEL_PIN 11
#define AUX2_PIXEL_PIN 12
#define AUX3_PIXEL_PIN 13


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

    auto irqManager = std::make_shared<DmaIrqManager>(DMA_IRQ_0);
    auto pixelProgram =  std::make_shared<PixelPioProgram>(pio0);
    auto neopixels = std::make_shared<NeoPixelBuffer>(irqManager, pixelProgram, PIXEL_PIN, PIXEL_COUNT);
    auto aux1Neopixels = std::make_shared<NeoPixelBuffer>(irqManager, pixelProgram, AUX1_PIXEL_PIN, 100);
    auto aux2Neopixels = std::make_shared<NeoPixelBuffer>(irqManager, pixelProgram, AUX2_PIXEL_PIN, 100);
    auto aux3Neopixels = std::make_shared<NeoPixelBuffer>(irqManager, pixelProgram, AUX3_PIXEL_PIN, 100);

    auto animationRunner = std::make_shared<AnimationRunner>();
    animationRunner->AddPixels(neopixels);
    animationRunner->AddPixels(aux1Neopixels);
    animationRunner->AddPixels(aux2Neopixels);
    animationRunner->AddPixels(aux3Neopixels);


    // Turn of all pixels initially
    neopixels->SetAnimation(std::make_unique<PixelMapperAnimation>(20));
    aux1Neopixels->SetAnimation(std::make_unique<OffsetPixelMapperAnimation>(neopixel(255,255,255), 4, 0, 300));
    aux2Neopixels->SetAnimation(std::make_unique<OffsetPixelMapperAnimation>(neopixel(255,255,255), 4, 100, 300));
    aux3Neopixels->SetAnimation(std::make_unique<OffsetPixelMapperAnimation>(neopixel(255,255,255), 4, 200, 300));
    animationRunner->Start();

    // Store flash settings at the very top of Flash memory
    // ALL STORED DATA WILL BE LOST IF THESE ARE CHANGED
    const uint32_t StorageSize = STORAGE_SECTORS * FLASH_SECTOR_SIZE;

    auto config = std::make_shared<DeviceConfig>(StorageSize, STORAGE_BLOCK_SIZE);

    DBG_PUT("Starting MikuLight...\n");

    auto mikuLight = std::make_shared<MikuLight>(config, neopixels);

    mikuLight->LoadConfig();

    const auto &animations = mikuLight->GetAvailableAnimations();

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

