
#include "mikuPixel.h"
#include "PixelPioProgram.h"
#include "neopixel.pio.h"

PixelPioProgram::PixelPioProgram(PIO pio)
:   _pio(pio)
{
    _programOffset = pio_add_program(_pio, &neopixel_program);

}

void PixelPioProgram::InitProgram(uint stateMachine, uint pin, bool rgbw)
{
    neopixel_program_init(_pio, stateMachine, _programOffset, pin, rgbw);
}

PixelPioProgram::~PixelPioProgram()
{
    pio_remove_program(_pio, &neopixel_program, _programOffset);
}

