#include "mikuPixel.h"
#include "DmaIrqManager.h"
#include "hardware/dma.h"

static DmaIrqManager *_dmaIrqHandler[2] = {};

void __isr DmaIrqManager::DmaIrqHandlerEntry()
{
    if(dma_hw->ints0 && _dmaIrqHandler[0])
    {
        dma_hw->ints0 = _dmaIrqHandler[0]->DmaIrqHandler(dma_hw->ints0);
    }
    if(dma_hw->ints1 && _dmaIrqHandler[1])
    {
        dma_hw->ints1 = _dmaIrqHandler[1]->DmaIrqHandler(dma_hw->ints1);
    }
}

DmaIrqManager::DmaIrqManager(uint32_t dmaIrq) : _dmaIrq(dmaIrq)
{
    if(dmaIrq == DMA_IRQ_0)
    {
        if(_dmaIrqHandler[0])
        {
            DBG_PUT("DMA IRQ 0 handler already assigned!");
        }
        _dmaIrqHandler[0] = this;
    }
    else
    {
        if(_dmaIrqHandler[1])
        {
            DBG_PUT("DMA IRQ 1 handler already assigned!");
        }
        _dmaIrqHandler[1] = this;
    }

    irq_set_exclusive_handler(_dmaIrq, DmaIrqHandlerEntry);
    irq_set_enabled(_dmaIrq, true);
}

DmaIrqManager::~DmaIrqManager()
{
    irq_set_enabled(_dmaIrq, false);
    if(_dmaIrq == DMA_IRQ_0)
        _dmaIrqHandler[0] = nullptr;
    else
        _dmaIrqHandler[1] = nullptr;
}

uint32_t DmaIrqManager::DmaIrqHandler(uint32_t dmaMask)
{
    uint32_t handledMask = 0;

    auto channelMask = 1;
    for(uint32_t channel = 0; dmaMask && channel < _dmaChannelHandlers.size(); channel++)
    {
        if(dmaMask & channelMask)
        {
            // Call the handler if one exists
            if(_dmaChannelHandlers[channel])
            {
                _dmaChannelHandlers[channel]();
            }
            // Mark this channel as handled, in case of race where handler was removed
            handledMask |= channelMask;
            dmaMask &= ~channelMask; // Allow early-out
        }
        channelMask <<= 1;
    }

    // Acknowledge the interrupts that were handled
    return handledMask;
}

void DmaIrqManager::AddDmaChannelHandler(uint32_t channel, DmaChannelHandler handler)
{
    _dmaChannelHandlers[channel] = std::move(handler);
    dma_irqn_set_channel_enabled(_dmaIrq - DMA_IRQ_0, channel, true);

}

void DmaIrqManager::RemoveDmaChannelHandler(uint32_t channel)
{
    dma_irqn_set_channel_enabled(_dmaIrq - DMA_IRQ_0, channel, false);
    _dmaChannelHandlers[channel] = nullptr;
}
