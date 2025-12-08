#include "mikuPixel.h"
#include "version.h"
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
#include "NeoPixelController.h"
#include "DmaIrqManager.h"
#include "MikuSignatureSmall.h"
#include <stdlib.h>
#include "deviceConfig.h"
#include "serviceControl.h"
#include "AnimationRunner.h"

// Animation includes
#include "animations/SolidMikuAnimation.h"
#include "animations/PulsingMikuAnimation.h"
#include "animations/MikuPartCycleAnimation.h"
#include "animations/MikuSweepAnimation.h"
#include "animations/WelcomeAnimation.h"
#include "animations/PingAnimation.h"
#include "animations/RandomDropsAnimation.h"
#include "animations/MarqueeAnimation.h"
#include "animations/PixelStormAnimation.h"

// Tree-specific animations
#include "animations/TreeMarqueeAnimation.h"
#include "animations/TreeSpinAnimation.h"

// SD Card support
#include "sd_card.h"
#include "hw_config.h"
#include "my_rtc.h"
#include "SdCardMount.h"
#include "animations/PixelMapperAnimation.h"
#include "animations/TreePolkaAnimation.h"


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

void ListDirectory();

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

    sleep_ms(200);

    time_init();
    sd_init_driver();
    auto sdCard = sd_get_by_num(0); // Force initialization of the SD card

    auto irqManager = std::make_shared<DmaIrqManager>(DMA_IRQ_0);
    auto pixelProgram =  std::make_shared<PixelPioProgram>(pio0);
    const PixelStringDefinition signaturePixels = { PIXEL_PIN, PIXEL_COUNT };
    auto neopixels = std::make_shared<NeoPixelBuffer>(irqManager, pixelProgram, &signaturePixels, 1);

    PixelStringDefinition treePixelStrings[] =
    {
        { AUX1_PIXEL_PIN, 100 },
        { AUX2_PIXEL_PIN, 100 },
        { AUX3_PIXEL_PIN, 100 }
    };
    auto treePixels = std::make_shared<NeoPixelBuffer>(irqManager, pixelProgram, treePixelStrings, std::size(treePixelStrings));

    auto animationRunner = std::make_shared<AnimationRunner>();
    animationRunner->AddPixels(neopixels);
    animationRunner->AddPixels(treePixels);

    // Turn of all pixels initially
    neopixels->SetAnimation(std::make_unique<PixelMapperAnimation>(30));
    treePixels->SetAnimation(std::make_unique<OffsetPixelMapperAnimation>(neopixel(255,255,255), 4, 0, 300));
    animationRunner->Start();

    sleep_ms(4000);
    DBG_PUT("Starting MikuLight...\n");
    DBG_PUT("\n=== mikuPixel Build: " BUILD_TIMESTAMP " ===\n\n");

    DBG_PUT("The firmware update actually worked\n");


    // Store flash settings at the very top of Flash memory
    // ALL STORED DATA WILL BE LOST IF THESE ARE CHANGED
    const uint32_t StorageSize = STORAGE_SECTORS * FLASH_SECTOR_SIZE;

    auto config = std::make_shared<DeviceConfig>(StorageSize, STORAGE_BLOCK_SIZE);


    auto pixelPositions = std::make_shared<std::vector<PixelPosition>>(300);
    
    if(sd_card_detect(sdCard))
    {
        DBG_PRINT("Opening SD card %s\n", sd_get_drive_prefix(sdCard));
        SdCardMount mount(sdCard);
        if (mount.IsMounted())
        {
            DBG_PUT("SD Card mounted successfully.\n");

            char cwd[256];
            f_getcwd(cwd, 256);
            cwd[255] = 0;
            DBG_PRINT("Current working directory: %s\n", cwd);

            ListDirectory();

            // Open the CSV file that lists pixel positions
            FIL f;
            FRESULT fr = f_open(&f, "pixel_positions.csv", FA_READ);
            if(fr != FR_OK)
            {
                DBG_PRINT("Failed to open pixel_positions.csv: %d\n", fr);
            }
            else
            {
                DBG_PUT("Successfully opened pixel_positions.csv\n");
                char lineBuffer[64];

                if(!f_gets(lineBuffer, sizeof(lineBuffer), &f))
                {
                    DBG_PUT("Failed to read header line from CSV\n");
                }
                else
                {
                    DBG_PRINT("CSV Header: %s\n", lineBuffer);
                }
                auto stringIndex = 0;
                UINT bytesRead = 0;
                while(f_gets(lineBuffer, sizeof(lineBuffer), &f))
                {
                    DBG_PRINT("Read line: %s", lineBuffer);
                    PixelPosition pos;
                    int n;
                    int scanned = sscanf(lineBuffer, "%d,%d,%d,%d", &n, &pos.x, &pos.y, &pos.z);
                    if(scanned == 4)
                    {
                        (*pixelPositions)[n] = pos;
                    }
                }
                f_close(&f);
            }
        }
    } else {
        DBG_PUT("No SD Card detected.\n");
    }

    auto treeStringAnimationIndex = 0;
    treePixels->SetAnimation(std::make_unique<TreeMarqueeAnimation>(pixelPositions));

    // Define animation factories - use move semantics to avoid copying
    NeoPixelController::AnimationFactoryList animationFactories = {
        {"solid", "Solid Miku", []() { return std::make_unique<SolidMikuAnimation>(128); }},
        {"pulsing", "Pulsing Miku", []() { return std::make_unique<PulsingMikuAnimation>(); }},
        {"slowcycle", "Miku Part Cycle Slow", []() { return std::make_unique<MikuPartCycleAnimation>(1); }},
        {"fastcycle", "Miku Part Cycle Fast", []() { return std::make_unique<MikuPartCycleAnimation>(8); }},
        {"sweep", "Miku Sweep", []() { return std::make_unique<MikuSweepAnimation>(); }},
        {"welcome", "Welcome Sweep", []() { return std::make_unique<WelcomeAnimation>(); }},
        {"mapper", "LED Mapper", []() { return std::make_unique<PixelMapperAnimation>(30); }},
        {"ping", "Wifi Ping", []() { return std::make_unique<PingAnimation>(); }},
        {"drops", "Random Drops", []() { return std::make_unique<RandomDropsAnimation>(); }},
        {"raindrops", "Pixel Storm", []() { return std::make_unique<PixelStormAnimation>(false); }},
        {"mikudrops", "Miku Pixel Storm", []() { return std::make_unique<PixelStormAnimation>(true); }},
        {"marquee", "Marquee", []() { return std::make_unique<MarqueeAnimation>(); }},
    };

    auto mikuLight = std::make_shared<NeoPixelController>(config, neopixels, std::move(animationFactories), signatureLightConfigMagic);
    mikuLight->LoadConfig();

    NeoPixelController::AnimationFactoryList treeAnimations = {
        {"treemarquee", "Tree Marquee", [pixelPositions]() { return std::make_unique<TreeMarqueeAnimation>(pixelPositions); }},
        {"treespin", "Tree Spin", [pixelPositions]() { return std::make_unique<TreeSpinAnimation>(pixelPositions, false); }},
        {"fadingtreespin", "Fading Tree Spin", [pixelPositions]() { return std::make_unique<TreeSpinAnimation>(pixelPositions, true); }},
        {"treemapper", "Tree LED Mapper", []() { return std::make_unique<PixelMapperAnimation>(30); }},
        {"treepolka", "Tree Polka Dots", [pixelPositions]() { return std::make_unique<TreePolkaAnimation>(pixelPositions); }},
    };


    auto treeLight = std::make_shared<NeoPixelController>(config, treePixels, std::move(treeAnimations), treeLightConfigMagic);
    treeLight->LoadConfig();

    const auto animationCount = mikuLight->GetAvailableAnimations().size();
    const auto treeAnimationsCount = treeLight->GetAvailableAnimations().size();

    auto plusPushed = false;
    auto minusPushed = false;
    auto animationIndex = 0;
    auto treeAnimationIndex = 0;
    auto minusHold = 0;
    auto plusHold = 0;
    while(true)
    {
        doPollingSleep(100);
        
        if(!gpio_get(PIN_PLUS))
        {
            if(!plusPushed)
            {
                plusPushed = true;
                DBG_PUT("Plus pushed\n");
                animationIndex = (animationIndex + 1) % animationCount;
                mikuLight->StartAnimation(animationIndex);
            }
            plusHold++;
            if(plusHold == 10)
            {
                DBG_PUT("Turning off signature\n");
                mikuLight->SwitchOff();
            }
        }
        else
        {
            plusPushed = false;
            plusHold = 0;
        }

        if(!gpio_get(PIN_MINUS) && !plusPushed)
        {
            if(!minusPushed)
            {
                minusPushed = true;
                DBG_PUT("Minus pushed\n");
                treeAnimationIndex = (treeAnimationIndex + 1) % treeAnimationsCount;
                treeLight->StartAnimation(treeAnimationIndex);
            }
            minusHold++;
            if(minusHold == 10)
            {
                DBG_PUT("Disabling current animation\n");
                treeLight->SwitchOff();
            }
        }
        else
        {
            minusPushed = false;
            minusHold = 0;
        }
    }
}

void ListDirectory()
{
    DIR dir;
    if (f_opendir(&dir, ".") == FR_OK)
    {
        DBG_PUT("Current directory contents:\n");
        while (true)
        {
            FILINFO finfo;
            // Read a directory item
            FRESULT res = f_readdir(&dir, &finfo);
            if (res != FR_OK || !finfo.fname[0])
                break;
            // Convert the name to a normal string
            DBG_PRINT("  %s\n", finfo.fname);
        }
    }
    else
    {
        DBG_PUT("Failed to open root directory.\n");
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
    
    auto needReset = config->GetLightConfig(signatureLightConfigMagic) == nullptr;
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

