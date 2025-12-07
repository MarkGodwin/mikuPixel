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
#include "animations/TreeMarqueeAnimation.h"
#include "animations/TreeSpinAnimation.h"
#include "MikuLight.h"

// SD Card includes
#include "sd_card.h"
#include "hw_config.h"
#include "my_rtc.h"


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

    auto irqManager = std::make_shared<DmaIrqManager>(DMA_IRQ_0);
    auto pixelProgram =  std::make_shared<PixelPioProgram>(pio0);
    auto neopixels = std::make_shared<NeoPixelBuffer>(irqManager, pixelProgram, PIXEL_PIN, PIXEL_COUNT);
    std::shared_ptr<NeoPixelBuffer> auxNeopixels[] =
    {
         std::make_shared<NeoPixelBuffer>(irqManager, pixelProgram, AUX1_PIXEL_PIN, 100),    
         std::make_shared<NeoPixelBuffer>(irqManager, pixelProgram, AUX2_PIXEL_PIN, 100),
         std::make_shared<NeoPixelBuffer>(irqManager, pixelProgram, AUX3_PIXEL_PIN, 100),
    };

    auto animationRunner = std::make_shared<AnimationRunner>();
    animationRunner->AddPixels(neopixels);
    animationRunner->AddPixels(auxNeopixels[0]);
    animationRunner->AddPixels(auxNeopixels[1]);
    animationRunner->AddPixels(auxNeopixels[2]);


    // Turn of all pixels initially
    neopixels->SetAnimation(std::make_unique<PixelMapperAnimation>(20));
    auxNeopixels[0]->SetAnimation(std::make_unique<OffsetPixelMapperAnimation>(neopixel(255,255,255), 4, 0, 300));
    auxNeopixels[1]->SetAnimation(std::make_unique<OffsetPixelMapperAnimation>(neopixel(255,255,255), 4, 100, 300));
    auxNeopixels[2]->SetAnimation(std::make_unique<OffsetPixelMapperAnimation>(neopixel(255,255,255), 4, 200, 300));
    animationRunner->Start();

    // Store flash settings at the very top of Flash memory
    // ALL STORED DATA WILL BE LOST IF THESE ARE CHANGED
    const uint32_t StorageSize = STORAGE_SECTORS * FLASH_SECTOR_SIZE;

    auto config = std::make_shared<DeviceConfig>(StorageSize, STORAGE_BLOCK_SIZE);

    sleep_ms(6000);
    DBG_PUT("Starting MikuLight...\n");


    // This must be called before sd_get_drive_prefix:
    time_init();
    sd_init_driver();
    DBG_PUT("I'm about to read the contents of the SD Card, so wish me luck!\n");
    auto sdCard = sd_get_by_num(0); // Force initialization of the SD card

    std::shared_ptr<std::vector<PixelPosition>> pixelStrings[] =
    {
        std::make_shared<std::vector<PixelPosition>>(),
        std::make_shared<std::vector<PixelPosition>>(),
        std::make_shared<std::vector<PixelPosition>>()
    };
    
    if(sd_card_detect(sdCard))
    {
        DBG_PRINT("Opening SD card %s\n", sd_get_drive_prefix(sdCard));
        FRESULT fr = f_mount(&sdCard->state.fatfs, sd_get_drive_prefix(sdCard), 1);
        if (FR_OK != fr) {
            DBG_PRINT("f_mount error: %d\n", fr);
        } else {
            DBG_PUT("SD Card mounted successfully.\n");

            char cwd[256];
            f_getcwd(cwd, 256);
            cwd[255] = 0;
            DBG_PRINT("Current working directory: %s\n", cwd);

            ListDirectory();

            // Open the CSV file that lists pixel positions
            FIL f;
            fr = f_open(&f, "pixel_positions.csv", FA_READ);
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
                    DBG_PRINT("Scanned %d values from line: %d, %d, %d, %d\n", scanned, n, pos.x, pos.y, pos.z);
                    int stringIndex = n / 100;
                    if(scanned == 4)
                    {
                        pixelStrings[stringIndex]->push_back(pos);
                    }
                }
                f_close(&f);
            }
            f_unmount(sd_get_drive_prefix(sdCard));
        }
    } else {
        DBG_PUT("No SD Card detected.\n");
    }

    auto treeStringAnimationIndex = 0;
    for(auto stringIndex = 0; stringIndex < 3; stringIndex++)
    {
        auxNeopixels[stringIndex]->SetAnimation(std::make_unique<TreeMarqueeAnimation>(pixelStrings[stringIndex]));
    }


    auto mikuLight = std::make_shared<MikuLight>(config, neopixels);

    mikuLight->LoadConfig();

    const auto &animations = mikuLight->GetAvailableAnimations();

    auto plusPushed = false;
    auto minusPushed = false;
    auto animationIndex = 0;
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
                animationIndex = (animationIndex + 1) % animations.size();
                mikuLight->StartAnimation(animationIndex);
            }
            plusHold++;
            if(plusHold == 10)
            {
                DBG_PUT("Cycling tree string animation\n");
                treeStringAnimationIndex = (treeStringAnimationIndex + 1) % 3;
                // Best and most extensible code ever:
                if(treeStringAnimationIndex == 0)
                {
                    for(auto stringIndex = 0; stringIndex < 3; stringIndex++)
                    {
                        auxNeopixels[stringIndex]->SetAnimation(std::make_unique<TreeMarqueeAnimation>(pixelStrings[stringIndex]));
                    }
                }
                else if(treeStringAnimationIndex == 1)
                {
                    for(auto stringIndex = 0; stringIndex < 3; stringIndex++)
                    {
                        auxNeopixels[stringIndex]->SetAnimation(std::make_unique<TreeSpinAnimation>(pixelStrings[stringIndex]));
                    }
                }
                else if(treeStringAnimationIndex == 2)
                {
                    for(auto stringIndex = 0; stringIndex < 3; stringIndex++)
                    {
                        auxNeopixels[stringIndex]->SetAnimation(std::make_unique<PixelMapperAnimation>(20));
                    }
                }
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
                animationIndex = (animationIndex + animations.size() - 1) % animations.size();
                mikuLight->StartAnimation(animationIndex);
            }
            minusHold++;
            if(minusHold == 10)
            {
                DBG_PUT("Disabling current animation\n");
                mikuLight->SwitchOff();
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

