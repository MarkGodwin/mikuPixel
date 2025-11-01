
#include <stdio.h>
#include <string.h>
#include "NeoPixelBuffer.h"
#include "neopixel.pio.h"
#include "mikuPixel.h"
#include "DmaIrqManager.h"


PixelPioProgram::PixelPioProgram(PIO pio)
:   _pio(pio)
{
    _programOffset = pio_add_program(_pio, &neopixel_program);

}

void PixelPioProgram::InitProgram(uint stateMachine, uint pin, bool rgbw)
{
    neopixel_program_init(_pio, stateMachine, _programOffset, pin, rgbw);
}

PixelPioProgram::~PixelPioProgram()
{
    pio_remove_program(_pio, &neopixel_program, _programOffset);
}

NeoPixelBuffer::NeoPixelBuffer(std::shared_ptr<DmaIrqManager> irqManager, std::shared_ptr<PixelPioProgram> pixelProgram, uint32_t pixelPin, uint32_t pixelCount)
:   _irqManager(std::move(irqManager)),
    _pixelProgram(std::move(pixelProgram)),
    _dmaChannel(dma_claim_unused_channel(true)),
    _stateMachine(pio_claim_unused_sm(pixelProgram->GetPio(), true)),
    _pixelPin(pixelPin),
    _pixelCount(pixelCount),
    _frontBuffer(pixelCount),
    _backBuffer(pixelCount)
{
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

