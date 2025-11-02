
#include <stdio.h>
#include <string.h>
#include "NeoPixelBuffer.h"
#include "mikuPixel.h"
#include "DmaIrqManager.h"
#include "IAnimation.h"
#include "SpinLock.h"
#include "PixelPioProgram.h"

NeoPixelBuffer::NeoPixelBuffer(std::shared_ptr<DmaIrqManager> irqManager, std::shared_ptr<PixelPioProgram> pixelProgram, uint32_t pixelPin, uint32_t pixelCount)
:   _irqManager(std::move(irqManager)),
    _pixelProgram(std::move(pixelProgram)),
    _dmaChannel(dma_claim_unused_channel(true)),
    _stateMachine(pio_claim_unused_sm(pixelProgram->GetPio(), true)),
    _pixelPin(pixelPin),
    _pixelCount(pixelCount),
    _frontBuffer(pixelCount),
    _backBuffer(pixelCount),
    _animationFrame(0),
    _nextFrameSwitch(0)
{
    _animationLockNum = spin_lock_claim_unused(true);
    _animationLock = spin_lock_init(_animationLockNum);


    // Attach the program to this buffer's state machine and output pin
    _pixelProgram->InitProgram(_stateMachine, pixelPin, false);

    sem_init(&_swapReady, 1, 1);

    // Set up the DMA channel to pipe the bit data to the PIO program
    auto config = dma_channel_get_default_config(_dmaChannel);
    channel_config_set_dreq(&config, pio_get_dreq(_pixelProgram->GetPio(), _stateMachine, true));
    dma_channel_configure(_dmaChannel,
                          &config,
                          &_pixelProgram->GetPio()->txf[_stateMachine],
                          NULL,
                          _pixelCount, // Each pixel value is a DMA_SIZE_32 word
                          false);

    _irqManager->AddDmaChannelHandler(_dmaChannel, [this]() {
        // After the DMA is complete, there needs to be a delay to allow the pixels to latch
        add_alarm_in_us(400, NeoPixelBuffer::LatchDelayCompleteEntry, this, true);
    });


}

NeoPixelBuffer::~NeoPixelBuffer()
{
    DBG_PRINT("Destroying NeoPixelBuffer for PIN %d\n", _pixelPin);
    sem_acquire_blocking(&_swapReady);

    _irqManager->RemoveDmaChannelHandler(_dmaChannel);
    dma_channel_cleanup(_dmaChannel);
    dma_channel_unclaim(_dmaChannel);
}

int64_t NeoPixelBuffer::LatchDelayCompleteEntry(alarm_id_t id, void *userData)
{
    auto pthis = (NeoPixelBuffer *)userData;
    return pthis->LatchDelayComplete();
}

int64_t NeoPixelBuffer::LatchDelayComplete()
{
    auto x = sem_release(&_swapReady);
    if(!x)
        puts("Unlock fail");
    return 0;
}

void NeoPixelBuffer::SetAnimation(std::shared_ptr<IAnimation> animation)
{
    SpinLock lock(_animationLock);
    __compiler_memory_barrier();
    _newAnimation = std::move(animation);
}

void NeoPixelBuffer::DrawFrame(uint32_t frameCounter)
{
    {
        SpinLock lock(_animationLock);
        __compiler_memory_barrier();
        if(_newAnimation)
        {
            _currentAnimation = std::move(_newAnimation);
            _animationFrame = 0;
            _nextFrameSwitch = frameCounter;
        }
        __compiler_memory_barrier();
    }


    if(_currentAnimation && frameCounter == _nextFrameSwitch)
    {
        // Show the previous frame
        Swap();

        // Draw the current animation frame
        auto frameDelay = _currentAnimation->DrawFrame(GetCurrentFrame(), _animationFrame);
        _animationFrame++;
        _nextFrameSwitch = frameCounter + (frameDelay / 16);
    }
}
