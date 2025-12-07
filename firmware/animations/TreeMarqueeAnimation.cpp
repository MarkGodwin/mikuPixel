#include "mikuPixel.h"
#include "TreeMarqueeAnimation.h"

struct DirectionVector {
    int x;
    int y;
    int z;
};

static const DirectionVector directions[] = {
    {1, 0, 0},
    {0, 1, 0},
    {0, 0, 1},
    {-1, 0, 0},
    {0, -1, 0},
    {0, 0, -1}
};

uint32_t TreeMarqueeAnimation::DrawFrame(NeoPixelFrame frame, uint32_t frameCounter)
{
    const neopixel magenta(80, 0, 80);
    const neopixel cyan(0, 80, 80);

    auto offset = frameCounter & 2047;

    if(offset == 0)
        _directionIndex = (_directionIndex + 1) % (sizeof(directions)/sizeof(directions[0]));

    const auto dir = &directions[_directionIndex];
    for(auto i = 0; i < _pixelPositions->size(); i++)
    {
        // Given the frame offset, colour each pixel according to whether they are in the magenta or cyan band
        // such that the bands move in the current direction and have a width of 64 units, moving at ~1 units per frame
        auto pos = (*_pixelPositions)[i];
        auto projection = pos.x * dir->x + pos.y * dir->y + pos.z * dir->z;
        auto bandPosition = projection + offset; // Scale position and speed
        int bandIndex = bandPosition & 63;
        if(bandIndex < 32)
            frame.SetPixel(i, magenta.gammaCorrected());
        else
            frame.SetPixel(i, cyan.gammaCorrected());
    }

    return 1000 / 60;

}