#include "mikuPixel.h"
#include "PixelMapperAnimation.h"

#include "NeoPixelBuffer.h"

uint32_t PixelMapperAnimation::DrawFrame(NeoPixelFrame frame, uint32_t frameCounter)
{
    // Clear the frame buffer
    frame.Clear();

    int currentPixel = (frameCounter) % frame.GetPixelCount();
    frame.SetPixel(currentPixel, neopixel((frameCounter & 127) + 80, (frameCounter & 63) + 10, (frameCounter & 31)+80).gammaCorrected());

    return _frameDelay;
}    

uint32_t OffsetPixelMapperAnimation::DrawFrame(NeoPixelFrame frame, uint32_t frameCounter)
{
    // Clear the frame buffer
    frame.Clear();

    int currentPixel = (frameCounter) % _length;

    if(currentPixel >= _offset && currentPixel < (_offset + frame.GetPixelCount()))
    {
        frame.SetPixel(currentPixel - _offset, _colour);
    }

    return _frameDelay;
}