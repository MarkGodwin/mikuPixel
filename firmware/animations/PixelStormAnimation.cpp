#include "PixelStormAnimation.h"
#include "mikuPixel.h"
#include "MikuSignatureSmall.h"
#include <random>
#include "pico/rand.h"

PixelStormAnimation::PixelStormAnimation(bool mikuMode)
:   _randomGen([] {
            std::seed_seq seq{
            get_rand_32(), get_rand_32(),
            get_rand_32(), get_rand_32()
        };
        return std::mt19937(seq);
    }()),
    _currentBuffer(std::make_unique<GridArray>()),
    _nextBuffer(std::make_unique<GridArray>()),
    _mikuMode(mikuMode)
{
    // Initialize buffer to black
    for (auto& row : *_currentBuffer) {
        row.fill(neopixel(0, 0, 0));
    }

}

neopixel PixelStormAnimation::GenerateRandomColor()
{
    if(!_mikuMode)
    {
        std::uniform_int_distribution<> brightChannelDistribution(0, 2);
        std::uniform_int_distribution<> colourDistribution(0, 255);
        std::uniform_int_distribution<> brightDistribution(127, 255);
        
        uint8_t c1 = colourDistribution(_randomGen);
        uint8_t c2 = colourDistribution(_randomGen);
        uint8_t b = brightDistribution(_randomGen);
        int primary = brightChannelDistribution(_randomGen);
        
        switch(primary) {
            case 0: return neopixel(b, c1, c2);
            case 1: return neopixel(c1, b, c2);
            case 2: return neopixel(c1, c2, b);
        }
    }

    // Miku mode: shades of magenta and cyan
    std::uniform_int_distribution<> brightnessDistribution(100, 255);
    std::uniform_int_distribution<> shadeDistribution(0, 1);
    uint8_t toc = shadeDistribution(_randomGen);
    uint8_t b = brightnessDistribution(_randomGen);
    if(toc == 0)
        return neopixel(b, 0, b);
    else    
        return neopixel(0, b, b);
}



PixelStormAnimation::GridArray *PixelStormAnimation::ApplyBlurKernel()
{
    auto &nextBuffer = *(_nextBuffer.get());
    auto &currentBuffer = *(_currentBuffer.get());

    const int kernel[] = { 2, 2, 2, 2, 4, 2, 2, 2, 2 };

    // Apply 3x3 blur kernel and decay
    for (int y = 0; y < GRID_HEIGHT; y++) {
        for (int x = 0; x < GRID_WIDTH; x++) {
            uint32_t r = 0, g = 0, b = 0;
            int count = 0;

            // Gather color from neighbors
            for (int dy = -1; dy <= 1; dy++) {
                for (int dx = -1; dx <= 1; dx++) {
                    int nx = x + dx;
                    int ny = y + dy;
                    
                    if (nx >= 0 && nx < GRID_WIDTH && ny >= 0 && ny < GRID_HEIGHT) {
                        auto& pixel = currentBuffer[ny][nx];
                        r += pixel.red * kernel[count];
                        g += pixel.green * kernel[count];
                        b += pixel.blue * kernel[count];
                    }
                    count++;
                }
            }

            // Apply decay
            r /= 20;
            g /= 20;
            b /= 20;

            // Store result
            nextBuffer[y][x] = neopixel(
                r,
                g,
                b
            );
        }
    }

    // Swap buffers    
    std::swap(_currentBuffer, _nextBuffer);
    return _currentBuffer.get();
}

uint32_t PixelStormAnimation::DrawFrame(NeoPixelFrame frame, uint32_t frameCounter)
{
    // Apply blur effect
    auto &currentBuffer = *ApplyBlurKernel();

    std::uniform_int_distribution<> xDistribution(0ul, GRID_WIDTH-1);
    std::uniform_int_distribution<> yDistribution(0ul, GRID_HEIGHT-1);
    std::uniform_int_distribution<> dropDistribution(0ul, 99);
    
    if (frameCounter % 10 == 0 && (dropDistribution(_randomGen) < 90)) {  // 90% chance every 10 frames
        //DBG_PUT("Drip!\n");

        _drops.push_back(Drop{
            .x = xDistribution(_randomGen),
            .y = yDistribution(_randomGen),
            .color = GenerateRandomColor(),
            .framesRemaining = dropDistribution(_randomGen)/2 + 20
        });
    }
    
    for(auto it = _drops.begin(); it != _drops.end(); ) {
        currentBuffer[it->y][it->x] = it->color;
        it->framesRemaining--;
        if (it->framesRemaining <= 0) {
            it = _drops.erase(it);
        } else {
            ++it;
        }
    }

    // Map the grid to physical pixels
    for (uint32_t i = 0; i < PIXEL_COUNT; i++) {
        auto& pos = PixelPositions[i];
        frame.SetPixel(i, currentBuffer[pos.y][pos.x]);//.gammaCorrected());
    }

    return 1000 / 120;
}