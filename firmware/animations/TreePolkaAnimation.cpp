#include "mikuPixel.h"
#include "TreePolkaAnimation.h"
#include "pico/rand.h"
#include <cstring>


TreePolkaAnimation::TreePolkaAnimation(std::shared_ptr<std::vector<PixelPosition>> pixelPositions)
: _randomGen([] {
            std::seed_seq seq{
            get_rand_32(), get_rand_32(),
            get_rand_32(), get_rand_32()
        };
        return std::mt19937(seq);
    }()),
    _pixelPositions(std::move(pixelPositions))
{
    // No precomputation needed for this simple animation
}

uint32_t TreePolkaAnimation::DrawFrame(NeoPixelFrame frame, uint32_t frameCounter)
{
    constexpr neopixel polkaColour(0, 100, 100); // Bright cyan
    constexpr neopixel polkaColour2(100, 0, 100); // Bright magenta

    if(frameCounter & 127 == 0)
    {
        // Add a new dot at a random position in 3d space
        std::uniform_int_distribution<> pixelDistribution(0ul, 128);
        PixelPosition pixelPos { .x = pixelDistribution(_randomGen), .y = pixelDistribution(_randomGen), .z = pixelDistribution(_randomGen) };
        _dotPositions[_nextDot] = pixelPos;
        _nextDot = (_nextDot + 1) % std::size(_dotPositions);
    }

    // Light up each pixel, if it is close to any dot position
    for(uint32_t i = 0; i < frame.GetPixelCount(); ++i)
    {
        const auto &pos = (*_pixelPositions)[i];

        neopixel colour(0, 0, 0); // Off by default
        bool lit = false;
        for(auto doti = 0; doti < std::size(_dotPositions); ++doti)
        {
            const auto &dotPos = _dotPositions[doti];
            auto dx = pos.x - dotPos.x;
            auto dy = pos.y - dotPos.y;
            auto dz = pos.z - dotPos.z;
            auto distSq = dx * dx + dy * dy + dz * dz;
            if(distSq < 400) // Within ~20 units
            {
                colour += (doti % 2 == 0) ? polkaColour : polkaColour2;
            }
        }
        frame.SetPixel(i, colour.gammaCorrected());
    }


    return 1000 / 10; // Update at 10 FPS
}