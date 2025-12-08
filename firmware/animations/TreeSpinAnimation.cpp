#include "mikuPixel.h"
#include "TreeSpinAnimation.h"

TreeSpinAnimation::TreeSpinAnimation(std::shared_ptr<std::vector<PixelPosition>> pixelPositions, bool fade)
: _anglesX(pixelPositions->size()), 
  _anglesY(pixelPositions->size()), 
  _anglesZ(pixelPositions->size()),
  _fade(fade)
{
    // Precompute angles for each pixel around all three axes
    // Center of the tree at (64, 64) with Z as vertical
    for (size_t i = 0; i < pixelPositions->size(); ++i) {
        const auto& pos = (*pixelPositions)[i];
        
        // Coordinates relative to center
        float x = pos.x - 64.0f;
        float y = pos.y - 64.0f;
        float z = pos.z - 64.0f;
        
        // Angle around Z axis (horizontal rotation, looking down)
        _anglesZ[i] = atan2f(y, x) + (float)M_PI;
        
        // Angle around X axis (rotation around X, looking from right side)
        _anglesX[i] = atan2f(z, y) + (float)M_PI;
        
        // Angle around Y axis (rotation around Y, looking from front)
        _anglesY[i] = atan2f(z, x) + (float)M_PI;
    }
}

uint32_t TreeSpinAnimation::DrawFrame(NeoPixelFrame frame, uint32_t frameCounter)
{
    constexpr neopixel brightmagenta(180, 0, 180);
    constexpr neopixel magenta(80, 0, 80);
    constexpr neopixel brightcyan(0, 180, 180);
    constexpr neopixel cyan(0, 80, 80);

    // Every 2048 frames, increase segments to create more stripes
    auto offset = frameCounter & 0x7FF;
    if(offset == 0)
    {
        segments = ((segments) % 4) + 2; // Cycle through 2 to 4 segments
        
        // When segments wraps back to 2, switch to the next axis
        if(segments == 2)
        {
            currentAxis = (currentAxis + 1) % 3;  // 0->1->2->0
        }
    }

    // Calculate rotation offset based on frame counter
    float rotationOffset = (offset * 0.05f);
    float angleToSegment = segments / (2.0f * (float)M_PI);
    
    // Select the appropriate angle array based on current axis
    const std::vector<float>* angles;
    switch(currentAxis) {
        case 0: angles = &_anglesX; break;
        case 1: angles = &_anglesY; break;
        case 2: angles = &_anglesZ; break;
        default: angles = &_anglesZ; break;
    }
    
    // Colour each pixel based on its angle and the current rotation
    for(size_t i = 0; i < angles->size(); i++)
    {
        float angle = (*angles)[i];
        
        // Add rotation and wrap to 0 to 2*PI
        float rotatedAngle = fmodf((angle + rotationOffset), 2.0f * (float)M_PI);
        
        // Map angle to segment position (which segment this pixel belongs to)
        float segmentPosition = rotatedAngle * angleToSegment;
        
        // Determine which segment this pixel is in
        int segmentIndex = static_cast<int>(segmentPosition) % segments;

        if(_fade)
        {
            int segmentFraction = (segmentPosition - segmentIndex) * 255;
            if(segmentIndex % 2 == 0)
                frame.SetPixel(i, brightcyan.fade(255 - segmentFraction).gammaCorrected());
            else
                frame.SetPixel(i, brightmagenta.fade(255 - segmentFraction).gammaCorrected());
        }
        else
        {
            // Alternate colors between segments
            if(segmentIndex % 2 == 0)
                frame.SetPixel(i, magenta.gammaCorrected());
            else
                frame.SetPixel(i, cyan.gammaCorrected());
        }
    }

    return 1000 / 60;  // 60 FPS
}