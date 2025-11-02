#include "mikuPixel.h"
#include "MarqueeAnimation.h"
#include "MikuSignatureSmall.h"

uint32_t MarqueeAnimation::DrawFrame(NeoPixelFrame frame, uint32_t frameCounter)
{
    const neopixel magenta(80, 0, 80);
    const neopixel cyan(0, 80, 80);

    auto offset = frameCounter & 63;


    if(frameCounter & 0x800)
    {
        for(auto y = 0; y < GRID_HEIGHT; y++)
        {
            for(auto x = 0; x < GRID_WIDTH; x++)
            {
                GridBuffer[y][x] = ((y + offset) & 0x20) ? magenta : cyan;
            }
        }
    }
    else
    {
        for(auto x = 0; x < GRID_WIDTH; x++)
        {
            for(auto y = 0; y < GRID_HEIGHT; y++)
            {
                GridBuffer[y][x] = ((x + offset) & 0x20) ? magenta : cyan;
            }
        }
    }

    for(auto i = 0; i < PIXEL_COUNT; i++)
    {
        frame.SetPixel(i, GridBuffer[PixelPositions[i].y][PixelPositions[i].x]);
    }

    return 1000 / 60;

}