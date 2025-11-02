#pragma once

#include <memory>
#include "pico/sem.h"
#include "NeoPixelBuffer.h"
#include "IAnimation.h"

class IAnimation;

class AnimationRunner
{
public:
    AnimationRunner() :
        _stopRequested(false)
    {
    }

    void AddPixels(std::shared_ptr<NeoPixelBuffer> pixels)
    {
        _pixelBuffers.push_back(std::move(pixels));
    }

    void Start();

    void Shutdown();

    AnimationRunner(const AnimationRunner&) = delete;
    AnimationRunner& operator=(const AnimationRunner&) = delete;
private:

    void Worker();

    std::vector<std::shared_ptr<NeoPixelBuffer>> _pixelBuffers;

    volatile bool _stopRequested = false;

};

