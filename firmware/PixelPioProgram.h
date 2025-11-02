#pragma once

#include "hardware/pio.h"

class PixelPioProgram
{
    public:
        PixelPioProgram(PIO pio);
        ~PixelPioProgram();

        PIO GetPio() const { return _pio; }
        uint GetProgramOffset() const { return _programOffset; }

        void InitProgram(uint stateMachine, uint pin, bool rgbw);

    private:
        PIO _pio;
        uint _programOffset;
};
