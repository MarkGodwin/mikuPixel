#pragma once

#include "AnimationHelpers.h"
#include "NeoPixelBuffer.h"
#include <optional>

#define PIXEL_COUNT 64

#define SIG_CHAR_1 0
#define SIG_CHAR_1_LEN 10

#define SIG_CHAR_2L (SIG_CHAR_1 + SIG_CHAR_1_LEN)
#define SIG_CHAR_2L_LEN 5
#define SIG_CHAR_2M (SIG_CHAR_2L + SIG_CHAR_2L_LEN)
#define SIG_CHAR_2M_LEN 4
#define SIG_CHAR_2H (SIG_CHAR_2M + SIG_CHAR_2M_LEN)
#define SIG_CHAR_2H_LEN 5

#define SIG_CHAR_2 (SIG_CHAR_2L)
#define SIG_CHAR_2_LEN (SIG_CHAR_2L_LEN + SIG_CHAR_2M_LEN + SIG_CHAR_2H_LEN)

#define SIG_CHAR_3H (SIG_CHAR_2 + SIG_CHAR_2_LEN)
#define SIG_CHAR_3H_LEN 10

#define SIG_CHAR_3L (SIG_CHAR_3H + SIG_CHAR_3H_LEN)
#define SIG_CHAR_3L_LEN 9

#define SIG_CHAR_3 (SIG_CHAR_3H)
#define SIG_CHAR_3_LEN (SIG_CHAR_3H_LEN + SIG_CHAR_3L_LEN)

#define SIG_CHAR_4R (SIG_CHAR_3 + SIG_CHAR_3_LEN)
#define SIG_CHAR_4R_LEN 6
#define SIG_CHAR_4L (SIG_CHAR_4R + SIG_CHAR_4R_LEN)
#define SIG_CHAR_4L_LEN 5
#define SIG_CHAR_4 (SIG_CHAR_4R)
#define SIG_CHAR_4_LEN (SIG_CHAR_4R_LEN + SIG_CHAR_4L_LEN)

#define SIG_CHAR_5R  (SIG_CHAR_4 + SIG_CHAR_4_LEN)
#define SIG_CHAR_5R_LEN 4
#define SIG_CHAR_5L (SIG_CHAR_5R + SIG_CHAR_5R_LEN)
#define SIG_CHAR_5L_LEN 6

#define SIG_CHAR_5 (SIG_CHAR_5R)
#define SIG_CHAR_5_LEN (SIG_CHAR_5R_LEN + SIG_CHAR_5L_LEN)

struct MikuPart
{
    int index;
    int length;
    neopixel colour;

    constexpr MikuPart(int idx, int len, neopixel col) : index(idx), length(len), colour(col) {}
};

constexpr neopixel HairColour{0, 240, 150};
constexpr neopixel HairbandColour{255, 0, 200};
constexpr neopixel ShirtColour{190, 245, 220};
constexpr neopixel TieColour{0, 255, 100};
constexpr neopixel FaceColour{245, 140, 140};

constexpr MikuPart MikuChar1{ SIG_CHAR_1, SIG_CHAR_1_LEN, HairbandColour };
constexpr MikuPart MikuChar2L{ SIG_CHAR_2L, SIG_CHAR_2L_LEN, HairbandColour };
constexpr MikuPart MikuChar2M{ SIG_CHAR_2M, SIG_CHAR_2M_LEN, HairbandColour };
constexpr MikuPart MikuChar2H{ SIG_CHAR_2H, SIG_CHAR_2H_LEN, HairbandColour };
constexpr MikuPart MikuChar3H{ SIG_CHAR_3H, SIG_CHAR_3H_LEN, HairbandColour };
constexpr MikuPart MikuChar3L{ SIG_CHAR_3L, SIG_CHAR_3L_LEN, HairbandColour };
constexpr MikuPart MikuChar4R{ SIG_CHAR_4R, SIG_CHAR_4R_LEN, HairbandColour };
constexpr MikuPart MikuChar4L{ SIG_CHAR_4L, SIG_CHAR_4L_LEN, HairbandColour };
constexpr MikuPart MikuChar5R{ SIG_CHAR_5R, SIG_CHAR_5R_LEN, HairbandColour };
constexpr MikuPart MikuChar5L{ SIG_CHAR_5L, SIG_CHAR_5L_LEN, HairbandColour };
constexpr MikuPart NullPart{ -1, 0, neopixel(0) };

constexpr MikuPart mikuParts[] = {
    MikuChar1,
    MikuChar2L,
    MikuChar2M,
    MikuChar2H,
    MikuChar3H,
    MikuChar3L,
    MikuChar4R,
    MikuChar4L,
    MikuChar5R,
    MikuChar5L
};

constexpr MikuPart MikuChar1Agg[] = {
    MikuChar1,
    NullPart,
};

constexpr MikuPart MikuChar2Agg[] = {
    MikuChar2L,
    MikuChar2M,
    MikuChar2H,
    NullPart,
};

constexpr MikuPart MikuChar3Agg[] = {
    MikuChar3H,
    MikuChar3L,
    NullPart,
};

constexpr MikuPart MikuChar4Agg[] = {
    MikuChar4R,
    MikuChar4L,
    NullPart,
};

constexpr MikuPart MikuChar5Agg[] = {
    MikuChar5R,
    MikuChar5L,
    NullPart,
};

constexpr const MikuPart *AggregatedMikuParts[] = {
    MikuChar1Agg,
    MikuChar2Agg,
    MikuChar3Agg,
    MikuChar4Agg,
    MikuChar5Agg,
};



extern PositionMapping const PixelPositions[PIXEL_COUNT];

static constexpr int GRID_WIDTH = 48;
static constexpr int GRID_HEIGHT = 18;

extern neopixel GridBuffer[GRID_HEIGHT][GRID_WIDTH]; // For intermediate drawing before pixel mapping


struct Connection {
    int track;
    bool start; // True if connection is at start of track, false if at end
};

constexpr Connection NullConnection{ -1, false };

struct TrackPart {
    int start;
    int end;
    std::array<Connection, 3> startConnections;
    std::array<Connection, 3> endConnections;

    bool IsAtEnd(int position, int direction) const
    {
        return (direction > 0 && position == end) || (direction < 0 && position == start);
    }
    const Connection* GetConnections(bool atEnd) const
    {
        return atEnd ? endConnections.data() : startConnections.data();
    }
};


inline constexpr auto MikuTracks = std::to_array<TrackPart>({
/* 00 */    TrackPart { 0, 9, { Connection { 1, true }, NullConnection }, { Connection { 2, false }, NullConnection } },
/* 01 */    TrackPart { 10, 14, { Connection { 0, true }, NullConnection }, { NullConnection } },
/* 02 */    TrackPart { 15, 18, { NullConnection }, { Connection { 0, false }, NullConnection } },
/* 03 */    TrackPart { 19, 22, { Connection { 0, false }, NullConnection }, { Connection { 4, true }, NullConnection } },
/* 04 */    TrackPart { 23, 23, { Connection { 3, false },  NullConnection }, { Connection { 5, true }, NullConnection } },
/* 05 */    TrackPart { 24, 25, { Connection { 4, false }, NullConnection }, { Connection { 6, true }, NullConnection } },
/* 06 */    TrackPart { 27, 27, { Connection { 5, false }, NullConnection }, { NullConnection } },
/* 07 */    TrackPart { 28, 80, { NullConnection }, { NullConnection } },
/* 08 */    TrackPart { 81, 90, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 91, 95, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 96, 110, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 111, 125, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 126, 130, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 131, 139, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 140, 143, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 144, 151, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 70, 77, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 244, 246, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 173, 177, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 178, 182, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 152, 162, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 183, 188, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 163, 172, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 213, 214, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 195, 203, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 189, 194, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 204, 207, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 247, 276, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 287, 328, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 277, 286, { NullConnection }, { NullConnection } },
/* 1  */    TrackPart { 208, 212, { NullConnection }, { NullConnection } },
});