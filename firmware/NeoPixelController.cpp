
#include "mikuPixel.h"
#include "NeoPixelController.h"
#include <algorithm>
#include "NeoPixelBuffer.h"

#include "animations/PixelMapperAnimation.h"
#include "animations/SolidColourAnimation.h"

#include "ColourUtils.h"
#include "IAnimation.h"

NeoPixelController::NeoPixelController(
    std::shared_ptr<DeviceConfig> deviceConfig,
    std::shared_ptr<NeoPixelBuffer> mikuPixels,
    AnimationFactoryList animationFactories,
    uint32_t configBlockId
)
    : _deviceConfig(std::move(deviceConfig)),
    _mikuPixels(std::move(mikuPixels)),
    _animationNames(),
    _saveTimer([this] () { return SaveState(); }, 0),
    _animationFactories(std::move(animationFactories)),
    _configBlockId(configBlockId)
{
    // Build the name list once during construction
    _animationNames.reserve(_animationFactories.size());
    for (auto const& [name, description, factory] : _animationFactories) {
        _animationNames.emplace_back(name, description);
    }
}

void NeoPixelController::LoadConfig()
{
    auto loadedCfg = _deviceConfig->GetLightConfig(_configBlockId);
    if(loadedCfg)
    {
        _lightConfig = *loadedCfg;
        DBG_PRINT("Light config loaded, state %d\n", _lightConfig.state);
        switch(_lightConfig.state)
        {
            case LightState::Off:
                SetRgb(20, 20, 20); // Default on power-on
                break;
            case LightState::Miku:
                SetBrightness(_lightConfig.brightness);
                break;
            case LightState::Colour:
            {
                auto [r, g, b] = ::HSBtoRGB(_lightConfig.hue, _lightConfig.saturation, _lightConfig.brightness);
                SetRgb(r, g, b);
                break;
            }
            case LightState::Animation:
            {
                StartAnimation(_lightConfig.animationId, true);
                break;
            }
            case LightState::Pattern:
            {
                //ActivatePattern(_lightConfig.patternId);
                break;
            }
        }

        _saveTimer.ResetTimer(0);
    }
    else
    {
        DBG_PUT("No saved light config found, using defaults.\n");
    }

}

void NeoPixelController::SetRgb(int r, int g, int b)
{
    r = std::clamp(r, 0, 255);
    g = std::clamp(g, 0, 255);
    b = std::clamp(b, 0, 255);
    _mikuPixels->SetAnimation(std::make_shared<SolidColourAnimation>(neopixel(r, g, b).gammaCorrected()));

    auto [h, s, br] = ::RGBtoHSB(r, g, b);

    _lightConfig.hue = std::round(h * 10.0f) / 10.0f;
    _lightConfig.saturation = std::round(s * 10.0f) / 10.0f;
    _lightConfig.brightness = br;
    _lightConfig.animationId = 0;
    auto brval = std::to_string(br);

    if(r > 0 || g > 0 || b > 0)
    {
        _lightConfig.state = LightState::Colour;
    }
    else
    {
        _lightConfig.state == LightState::Off;
    }

    TriggerStateChanged();
}

/*
bool MikuLight::ActivatePattern(int patternId)
{
    auto pattern = _deviceConfig->GetPatternConfig(patternId);
    if(!pattern)
    {
        DBG_PUT("No such pattern to activate");
        return false; // No such pattern
    }

    _animationRunner->SetAnimation(std::make_shared<PatternSequenceAnimation>(patternId, _deviceConfig));
    _lightConfig.state = LightState::Pattern;
    _lightConfig.patternId = patternId;
    _lightConfig.animationId = 0;

    
    TriggerStateChanged();
    return true;
}*/


bool NeoPixelController::StartAnimation(int animationId, bool force)
{
    if(animationId < 0 || animationId >= _animationFactories.size())
    {
        DBG_PRINT("Unknown animation ID: %d\n", animationId);
        return false;
    }

    if(!force && _lightConfig.animationId == animationId)
        // Ignore requests to re-set the same current animation (usually "Solid" from HA)
        return true;
    
    auto &[_sn, _dn, factory] = _animationFactories[animationId];
    DBG_PRINT("Starting animation: %s (%s)\n", _dn.c_str(), _sn.c_str());
    _mikuPixels->SetAnimation(std::move(factory()));
    _lightConfig.state = LightState::Animation;
    _lightConfig.animationId = animationId;

    TriggerStateChanged();
    return true;
}

const std::vector<std::tuple<std::string,std::string>> &NeoPixelController::GetAvailableAnimations() const {
    return _animationNames;
}

void NeoPixelController::SetBrightness(int brightness)
{
    auto [r, g, b] = HSBtoRGB(_lightConfig.hue, _lightConfig.saturation, brightness);
    SetRgb(r, g, b);
}

void NeoPixelController::SetHueAndSaturation(float hue, float saturation)
{
    auto [r, g, b] = HSBtoRGB(hue, saturation, _lightConfig.brightness);
    SetRgb(r, g, b);
}

bool NeoPixelController::SwitchOn()
{
    if(_lightConfig.state == LightState::Off)
    {
        // Restore the previous colour/animation
        if(_lightConfig.animationId > 0)
            StartAnimation(_lightConfig.animationId);
        else
        {
            auto [r, g, b] = HSBtoRGB(_lightConfig.hue, _lightConfig.saturation, _lightConfig.brightness);
            SetRgb(r, g, b);
        }
    }
    return true;
}

bool NeoPixelController::SwitchOff()
{
    SetRgb(0, 0, 0);
    return true;
}

int NeoPixelController::GetAnimationByName(const std::string &name) const
{
    auto it = std::find_if(_animationFactories.begin(), _animationFactories.end(),
        [&name](const auto& tuple) {
            auto& [shortName, longName, _] = tuple;
            return shortName == name || longName == name;
        });
    if(it == _animationFactories.end())
    {
        DBG_PRINT("Unknown effect name: %s", name.c_str());
        return -1;
    }

    auto animationId = std::distance(_animationFactories.begin(), it);
    return animationId;
}

uint32_t NeoPixelController::SaveState()
{
    DBG_PUT("Saving light state to config\n");
    _deviceConfig->SaveLightConfig(_configBlockId, &_lightConfig);
    return 0;
}