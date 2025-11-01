#pragma once

#include <array>
#include <functional>

class DmaIrqManager
{
    public:
        DmaIrqManager(uint32_t dmaIrq);
        ~DmaIrqManager();

        using DmaChannelHandler = std::function<void()>;

        void AddDmaChannelHandler(uint32_t channel, DmaChannelHandler handler);
        void RemoveDmaChannelHandler(uint32_t channel);

    private:
        // Copying is unsafe
        DmaIrqManager(const DmaIrqManager &) = delete;
        DmaIrqManager &operator=(const DmaIrqManager &) = delete;

        static void __isr DmaIrqHandlerEntry();
        uint32_t DmaIrqHandler(uint32_t dmaMask);

        uint32_t _dmaIrq;
        std::array<DmaChannelHandler, 16> _dmaChannelHandlers;
};

