#pragma once

#include "NeoPixel.h"
#include "pico/stdlib.h"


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
