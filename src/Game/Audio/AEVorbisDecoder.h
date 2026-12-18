// PC only: the Ogg Vorbis decoder (AEVorbisDecoder.cpp), for the radio's streams and the user's tracks. Android has
// CAEMP3Decoder in its place.
#pragma once

// the Ogg Vorbis SDK 1.0.1's (deps/oggvorbis-win32sdk-1.0.1): ov_callbacks, OggVorbis_File (0x2d0 bytes), vorbis_info
// and the ov_ functions
#include <vorbis/vorbisfile.h>
#include "AEStreamingDecoder.h"

class CAEDataStream;

// 0x28 bytes
struct OpusStreamState;

class CAEVorbisDecoder : public CAEStreamingDecoder
{
    ov_callbacks m_Callbacks;  // 0x08
    OggVorbis_File *m_pOggFile;  // 0x18
    bool m_bInitialised;  // 0x1c
    bool m_bCheckLength;  // 0x1d: a stream shorter than 7 seconds doesn't initialise
    CAEDataStream *m_pDataStream;  // 0x20
    vorbis_info *m_pInfo;  // 0x24
    OpusStreamState *m_pOpus;  // null for Vorbis, non-null for Ogg Opus

public:
    CAEVorbisDecoder(CAEDataStream *dataStream, bool bStream);
    virtual bool Initialise();
    virtual long FillBuffer(void *, unsigned long);
    virtual long GetStreamLengthMs();
    virtual long GetStreamPlayTimeMs();
    virtual void SetCursor(unsigned long);
    virtual long GetSampleRate();
    virtual ~CAEVorbisDecoder();
    virtual int GetStreamID();
};
