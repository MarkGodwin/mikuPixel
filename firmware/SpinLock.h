#pragma once
#include "pico/multicore.h"

class SpinLock
{
public:
    SpinLock(spin_lock_t *lock): _lock(lock)
    {
        _irq = spin_lock_blocking(_lock);
    }
    ~SpinLock()
    {
        spin_unlock(_lock, _irq);
    }

private:
    spin_lock_t *_lock;
    int32_t _irq;
};
