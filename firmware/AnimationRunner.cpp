
#include "mikuPixel.h"
#include "AnimationRunner.h"
#include "pico/stdlib.h"
#include "pico/multicore.h"
#include "pico/flash.h"
#include "SpinLock.h"

static AnimationRunner *_theRunner = nullptr;


void AnimationRunner::Shutdown()
{
    _stopRequested = true;
}

void AnimationRunner::Start()
{
    _theRunner = this;
    multicore_launch_core1([]() {
        // Make sure the other core can fiddle with flash without us screwing everything up
        if(!flash_safe_execute_core_init())
        {
            // Unsafe to continue this thread...
            DBG_PUT("Flash init failed");
            return;
        }

        _theRunner->Worker();

        // Don't actually end the command thread, as we want to write to flash
        // and if we stop this thread, the flash write may fail because it can't
        // synchronise
        while(true)
            sleep_ms(1000);

        //flash_safe_execute_core_deinit();
    });
}

void AnimationRunner::Worker()
{
    uint32_t frameCounter = 0;
    uint32_t lastFrameDelay = 0;

    auto frameStart = get_absolute_time();
    while(true)
    {
        {
            __compiler_memory_barrier();
            if(_stopRequested)
                break;
        }

        const uint32_t frameDelay = 16; // Drive at fixed 62.5 FPS, the animations can skip frames as needed

        // Draw the current animation frame in all pixel buffers
        for(auto &pixelBuffer : _pixelBuffers)
        {
            pixelBuffer->DrawFrame(frameCounter);
        }
        frameCounter++;

        // Wait until the previous frame has been shown for the required time
        frameStart = delayed_by_ms(frameStart, frameDelay);
        sleep_until(frameStart);
    }
}
