#pragma once

#include "IAnimation.h"

#include "NeoPixelBuffer.h"
#include "TreePixels.h"

class TreeSpinAnimation : public IAnimation
{
public:
    TreeSpinAnimation(std::shared_ptr<std::vector<PixelPosition>> pixelPositions, bool fade = false);

    virtual uint32_t DrawFrame(NeoPixelFrame frame, uint32_t frameCounter) override;

private:
    std::vector<float> _anglesX;  // Angle for each pixel around X axis
    std::vector<float> _anglesY;  // Angle for each pixel around Y axis
    std::vector<float> _anglesZ;  // Angle for each pixel around Z axis
    int segments = 2;
    int currentAxis = 0;  // 0=X, 1=Y, 2=Z
    bool _fade;
};
