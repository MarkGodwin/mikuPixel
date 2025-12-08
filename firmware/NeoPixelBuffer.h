#pragma once

#include "pico/stdlib.h"
#include "pico/sem.h"
#include <string.h>
#include "hardware/dma.h"
#include <array>
#include <vector>
#include <cmath>
#include <functional>
#include "NeoPixel.h"
#include "NeoPixelFrame.h"

#include <memory>

class DmaIrqManager;
class IAnimation;
class PixelPioProgram;


class NeoPixelString
{
public:
    NeoPixelString(std::shared_ptr<DmaIrqManager> irqManager, std::shared_ptr<PixelPioProgram> pixelProgram, uint32_t pixelPin, uint32_t pixelCount);
    ~NeoPixelString();

    void WritePixels(const neopixel *pixels)
    {
        sem_acquire_blocking(&_swapReady);
        dma_channel_set_read_addr(_dmaChannel, pixels, true);
    }

private:
    NeoPixelString(const NeoPixelString &) = delete;
    NeoPixelString &operator=(const NeoPixelString &) = delete;

    static int64_t LatchDelayCompleteEntry(alarm_id_t id, void *userData);
    int64_t LatchDelayComplete();

    uint32_t _dmaChannel;
    uint32_t _stateMachine;

    std::shared_ptr<DmaIrqManager> _irqManager;
    std::shared_ptr<PixelPioProgram> _pixelProgram;

    semaphore _swapReady;

    uint32_t _pixelPin;
    uint32_t _pixelCount;

};

struct PixelStringDefinition
{
    uint32_t pin;
    uint32_t count;
};

class NeoPixelBuffer
{
    public:
        NeoPixelBuffer(std::shared_ptr<DmaIrqManager> irqManager, std::shared_ptr<PixelPioProgram> pixelProgram, const PixelStringDefinition *stringDefinitions, int32_t stringCount);

        void SetAnimation(std::shared_ptr<IAnimation> animation);

        void DrawFrame(uint32_t frameCounter);

    private:
        NeoPixelBuffer(const NeoPixelBuffer &) = delete;
        NeoPixelBuffer &operator=(const NeoPixelBuffer &) = delete;

        NeoPixelFrame GetCurrentFrame()
        {
            return NeoPixelFrame(_backBuffer.data(), _frontBuffer.data(), _pixelCount);
        }

        void Swap()
        {
            _frontBuffer.swap(_backBuffer);

            auto offset = 0;
            for(const auto &pixelString : _pixelStrings)
            {
                std::get<1>(pixelString)->WritePixels(_frontBuffer.data() + offset);
                offset += std::get<0>(pixelString);
            }
        }

        std::vector<std::tuple<int32_t, std::unique_ptr<NeoPixelString>>> _pixelStrings;

        std::shared_ptr<IAnimation> _newAnimation;
        std::shared_ptr<IAnimation> _currentAnimation;

        uint32_t _animationFrame;
        uint32_t _nextFrameSwitch;

        int _animationLockNum;
        spin_lock_t *_animationLock;

        uint32_t _pixelCount;
        std::vector<neopixel> _frontBuffer;
        std::vector<neopixel> _backBuffer;
};
