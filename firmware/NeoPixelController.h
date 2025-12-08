#pragma once

#include "deviceConfig.h"
#include <functional>
#include "scheduler.h"
#include "animations/TreePixels.h"

class MqttClient;
class NeoPixelBuffer;

class NeoPixelController
{
public:
    using AnimationFactory = std::function<std::unique_ptr<IAnimation>()>;
    using AnimationFactoryList = std::vector<std::tuple<std::string, std::string, AnimationFactory>>;

    NeoPixelController(
        std::shared_ptr<DeviceConfig> deviceConfig,
        std::shared_ptr<NeoPixelBuffer> mikuPixels,
        AnimationFactoryList animationFactories,
        uint32_t configBlockId
    );

    const std::vector<std::tuple<std::string,std::string>> &GetAvailableAnimations() const;

    void LoadConfig();
    void SetRgb(int r, int g, int b);

    void SetHueAndSaturation(float hue, float saturation);
    void SetBrightness(int brightness); // Special brightness shared between HSV and steady miku colours
    bool StartAnimation(int animationId, bool force = false);
    bool SwitchOn();
    bool SwitchOff();

    int GetAnimationByName(const std::string &name) const;
private:

    uint32_t SaveState();
    void TriggerStateChanged()
    {
        _saveTimer.ResetTimer(20000);
    }

    std::shared_ptr<NeoPixelBuffer> _mikuPixels;

    std::shared_ptr<DeviceConfig> _deviceConfig;
    std::shared_ptr<MqttClient> _mqttClient;
    ScheduledTimer _saveTimer; // Only save state after 60 seconds, to avoid flash wear

    AnimationFactoryList _animationFactories;
    std::vector<std::tuple<std::string, std::string>> _animationNames;

    LightConfig _lightConfig = { LightState::Miku, 0.0f, 0.0f, 127, 0, 0 };
    uint32_t _configBlockId;

};