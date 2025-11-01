#pragma once

#include "pico/stdlib.h"
#include "pico/sem.h"
#include <string.h>
#include "hardware/dma.h"
#include "hardware/pio.h"
#include <array>
#include <vector>
#include <cmath>
#include <functional>
#include "NeoPixel.h"

#include <memory>

class DmaIrqManager;

class NeoPixelFrame
{
    public:
        NeoPixelFrame(neopixel *backBuffer, const neopixel *frontBuffer, uint32_t pixelCount) :
        _backBuffer(backBuffer),
        _frontBuffer(frontBuffer),
        _pixelCount(pixelCount)
        {
        }

        void SetPixel(uint32_t x, uint32_t colour)
        {
            _backBuffer[x].colour = colour;
        }

        void SetPixel(uint32_t x, neopixel colour)
        {
            _backBuffer[x] = colour;
        }

        neopixel *GetBuffer() {
            return _backBuffer;
        }

        const neopixel *GetLastBuffer() {
            return _frontBuffer;
        }

        uint32_t GetPixelCount() const {
            return _pixelCount;
        }

        void Clear()
        {
            ::memset(_backBuffer, 0, sizeof(neopixel) * _pixelCount);
        }

    private:
        neopixel *_backBuffer;
        const neopixel *_frontBuffer;
        uint32_t _pixelCount;
};


class PixelPioProgram
{
    public:
        PixelPioProgram(PIO pio);
        ~PixelPioProgram();

        PIO GetPio() const { return _pio; }
        uint GetProgramOffset() const { return _programOffset; }

        void InitProgram(uint stateMachine, uint pin, bool rgbw);

    private:
        PIO _pio;
        uint _programOffset;
};

class NeoPixelBuffer
{
    public:
        NeoPixelBuffer(std::shared_ptr<DmaIrqManager> irqManager, std::shared_ptr<PixelPioProgram> pixelProgram, uint32_t pixelPin, uint32_t pixelCount);
        ~NeoPixelBuffer();

        void Swap()
        {
            _frontBuffer.swap(_backBuffer);

            sem_acquire_blocking(&_swapReady);
            dma_channel_set_read_addr(_dmaChannel, _frontBuffer.data(), true);
        }

        NeoPixelFrame GetCurrentFrame()
        {
            return NeoPixelFrame(_backBuffer.data(), _frontBuffer.data(), _pixelCount);
        }

    private:
        // Delete copy constructor and assignment operator
        NeoPixelBuffer(const NeoPixelBuffer &) = delete;
        NeoPixelBuffer &operator=(const NeoPixelBuffer &) = delete;

        static int64_t LatchDelayCompleteEntry(alarm_id_t id, void *userData);
        int64_t LatchDelayComplete();

        std::shared_ptr<DmaIrqManager> _irqManager;
        std::shared_ptr<PixelPioProgram> _pixelProgram;

        uint32_t _dmaChannel;
        uint32_t _stateMachine;

        semaphore _swapReady;

        uint32_t _pixelPin;
        uint32_t _pixelCount;
        std::vector<neopixel> _frontBuffer;
        std::vector<neopixel> _backBuffer;
};
