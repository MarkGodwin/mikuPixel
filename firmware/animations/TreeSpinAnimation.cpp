#include "mikuPixel.h"
#include "TreeSpinAnimation.h"

TreeSpinAnimation::TreeSpinAnimation(std::shared_ptr<std::vector<PixelPosition>> pixelPositions)
: _angles(pixelPositions->size())
{
    // Precompute angles for each pixel
    for (size_t i = 0; i < pixelPositions->size(); ++i) {
        const auto& pos = (*pixelPositions)[i];
        float y = pos.y - 64;
        float x = pos.x - 64;
        float angle = atan2f(y, x) + (float)M_PI;
        _angles[i] = angle;
    }
}

uint32_t TreeSpinAnimation::DrawFrame(NeoPixelFrame frame, uint32_t frameCounter)
{
    const neopixel magenta(80, 0, 80);
    const neopixel cyan(0, 80, 80);

    // Every ~30 seconds (at 60fps, 1800 frames), increase segments to create more stripes
    auto offset = frameCounter & 0x7FF;
    if(offset == 0)
    {
        segments = ((segments - 1) % 4) + 2; // Cycle through 2 to 5 segments
    }

    // Calculate rotation offset based on frame counter
    // Use integer arithmetic: rotation advances by a fixed amount per frame
    float rotationOffset = (offset * 0.05f);
    float angleToSegment = segments / (2.0f * (float)M_PI);
    
    // Colour each pixel based on its angle and the current rotation
    for(size_t i = 0; i < _angles.size(); i++)
    {
        float angle = _angles[i];
        
        // Add rotation and wrap to 0 to 2*PI
        float rotatedAngle = fmodf((angle + rotationOffset), 2.0f * (float)M_PI);
        
        // Map angle to segment position (which segment this pixel belongs to)
        float segmentPosition = rotatedAngle * angleToSegment;
        
        // Determine which segment this pixel is in
        int segmentIndex = static_cast<int>(segmentPosition) % segments;
        
        // Alternate colors between segments
        if(segmentIndex % 2 == 0)
            frame.SetPixel(i, magenta.gammaCorrected());
        else
            frame.SetPixel(i, cyan.gammaCorrected());
    }

    return 1000 / 60;  // 60 FPS
}