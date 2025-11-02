#pragma once

#include "IAnimation.h"
#include "NeoPixel.h"

class PixelMapperAnimation : public IAnimation
{
public:
    PixelMapperAnimation(uint32_t frameRate)
    :   _frameDelay(1000/frameRate)
    {
    }

    virtual uint32_t DrawFrame(NeoPixelFrame frame, uint32_t frameCounter) override;

    private:
        uint32_t _frameDelay;  // Milliseconds per frame
};


class OffsetPixelMapperAnimation : public IAnimation
{
public:
    OffsetPixelMapperAnimation(neopixel colour, uint32_t frameRate, uint32_t offset, uint32_t length)
    :   _colour(colour),
        _frameDelay(1000/frameRate),
        _offset(offset),
        _length(length)
    {
    }

    virtual uint32_t DrawFrame(NeoPixelFrame frame, uint32_t frameCounter) override;

    private:
        neopixel _colour;
        uint32_t _frameDelay;  // Milliseconds per frame
        uint32_t _offset;
        uint32_t _length;
};
