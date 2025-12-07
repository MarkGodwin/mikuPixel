#pragma once

#include "sd_card.h"

class SdCardMount
{
public:
    SdCardMount(sd_card_t *sdCard) : _sdCard(sdCard)
    {
        _result = f_mount(&sdCard->state.fatfs, sd_get_drive_prefix(sdCard), 1);
    }

    bool IsMounted() const
    {
        return _result == FR_OK;
    }

    ~SdCardMount()
    {
        if(_result == FR_OK)
        {
            f_unmount(sd_get_drive_prefix(_sdCard));
        }
    }

private:
    FRESULT _result;
    sd_card_t *_sdCard;
};
