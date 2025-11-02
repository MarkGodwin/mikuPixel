#pragma once

#include "IAnimation.h"

class WelcomeAnimation : public IAnimation
{
public:

    virtual uint32_t DrawFrame(NeoPixelFrame frame, uint32_t frameCounter) override;

};
