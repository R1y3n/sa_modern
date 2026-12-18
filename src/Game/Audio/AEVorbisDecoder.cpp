// PC only: the Ogg Vorbis decoder, for the radio's streams and the user's tracks, through vorbisfile. Android has
// CAEMP3Decoder in its place. Written from the asm.
// Extended: also decodes Ogg Opus streams (same interface) for compressed streams.
#include "AEDataStream.h"
#include "AEVorbisDecoder.h"

#include <ogg/ogg.h>
#ifdef GTASA_HAVE_OPUS
#include <opus/opus_multistream.h>
#include <string.h>
#endif

// PC only, so the original's layout is the evidence for this place: its constructor (5026b0) comes out after every
// other function and `??_G` (502700) right after it, so the constructor was defined first, making the vtable's first
// store, and waited on the four callbacks it takes the addresses of, defined after it
// (docs/symptoms/2026-11-28-0533-cpx-a-g-that-waits-*)
size_t vorbisReadCB(void *ptr, size_t size, size_t nmemb, void *datasource);
int vorbisSeekCB(void *datasource, ogg_int64_t offset, int whence);
int vorbisCloseCB(void *datasource);
long vorbisTellCB(void *datasource);

// The numbers left bare in this file (#4452): the 1000 ms a second of vorbisfile's times

struct OpusStreamState
{
#ifdef GTASA_HAVE_OPUS
    ogg_sync_state oy;
    ogg_stream_state os;
    ogg_page og;
    ogg_packet op;
    OpusMSDecoder *msdec;
    int channels;
    int preskip;
    opus_int32 sampleRate; // always 48000 for opus
    ogg_int64_t pcmPos;    // samples (per channel) decoded, including preskip
    ogg_int64_t pcmTotal;  // -1 if unknown
    bool headersDone;
    bool hasStream;
    // temp decode buffer
    opus_int16 pcm[960*6*2]; // max 120ms * 2ch
    int pcmLen;
    int pcmOff;
#else
    int dummy;
#endif
};

static void OpusStateInit(OpusStreamState *s)
{
#ifdef GTASA_HAVE_OPUS
    memset(s, 0, sizeof(*s));
    ogg_sync_init(&s->oy);
    s->pcmTotal = -1;
    s->sampleRate = 48000;
#endif
}

static void OpusStateClear(OpusStreamState *s)
{
#ifdef GTASA_HAVE_OPUS
    if (s->msdec) { opus_multistream_decoder_destroy(s->msdec); s->msdec = NULL; }
    if (s->hasStream) { ogg_stream_clear(&s->os); s->hasStream = false; }
    ogg_sync_clear(&s->oy);
#endif
}

#ifdef GTASA_HAVE_OPUS
static int OpusReadPage(CAEDataStream *ds, ogg_sync_state *oy, ogg_page *og)
{
    while (ogg_sync_pageout(oy, og) != 1)
    {
        char *buf = ogg_sync_buffer(oy, 4096);
        if (!buf) return -1;
        long n = ds->FillBuffer(buf, 4096);
        if (n <= 0) return -1;
        ogg_sync_wrote(oy, n);
    }
    return 0;
}

static bool OpusParseHead(const unsigned char *p, size_t n, OpusStreamState *s)
{
    if (n < 19) return false;
    if (memcmp(p, "OpusHead", 8) != 0) return false;
    if (p[8] != 1) return false; // version
    s->channels = p[9];
    s->preskip = p[10] | (p[11]<<8);
    // sample rate at 12-15 (original input rate) but opus always decodes at 48000
    s->sampleRate = 48000;
    unsigned char mappingFamily = p[18];
    int streams = 1, coupled = 0;
    unsigned char mapping[256];
    if (mappingFamily == 0)
    {
        if (s->channels > 2) return false;
        streams = 1;
        coupled = (s->channels == 2) ? 1 : 0;
        mapping[0] = 0; mapping[1] = 1;
    }
    else
    {
        if (n < 21 + (size_t)s->channels) return false;
        streams = p[19];
        coupled = p[20];
        if (streams + coupled > 255) return false;
        for (int i = 0; i < s->channels; i++) mapping[i] = p[21+i];
    }
    int err = 0;
    s->msdec = opus_multistream_decoder_create(48000, s->channels, streams, coupled, mapping, &err);
    return (err == OPUS_OK && s->msdec != NULL);
}
#endif

CAEVorbisDecoder::CAEVorbisDecoder(CAEDataStream *dataStream, bool bStream)
    : CAEStreamingDecoder(dataStream), m_bInitialised(false), m_bCheckLength(bStream), m_pDataStream(dataStream),
      m_pInfo(NULL), m_pOpus(NULL)
{
    m_pOggFile = NULL;
    m_Callbacks.read_func = vorbisReadCB;
    m_Callbacks.close_func = vorbisCloseCB;
    m_Callbacks.seek_func = vorbisSeekCB;
    m_Callbacks.tell_func = vorbisTellCB;
}

CAEVorbisDecoder::~CAEVorbisDecoder()
{
#ifdef GTASA_HAVE_OPUS
    if (m_pOpus)
    {
        OpusStateClear(m_pOpus);
        delete m_pOpus;
        m_pOpus = NULL;
    }
#endif
    if (m_pOggFile)
    {
        ov_clear(m_pOggFile);
        delete m_pOggFile;
    }
}

int CAEVorbisDecoder::GetStreamID()
{
    return m_pDataStream->m_ID;
}

long CAEVorbisDecoder::FillBuffer(void *pBuffer, unsigned long size)
{
#ifdef GTASA_HAVE_OPUS
    if (m_pOpus)
    {
        unsigned char *out = (unsigned char *)pBuffer;
        unsigned long total = 0;
        while (total < size)
        {
            if (m_pOpus->pcmOff < m_pOpus->pcmLen)
            {
                unsigned long avail = (unsigned long)(m_pOpus->pcmLen - m_pOpus->pcmOff) * 2 * m_pOpus->channels;
                unsigned long want = size - total;
                unsigned long take = avail < want ? avail : want;
                memcpy(out + total, m_pOpus->pcm + m_pOpus->pcmOff * m_pOpus->channels, take);
                m_pOpus->pcmOff += (int)(take / (2 * m_pOpus->channels));
                total += take;
                continue;
            }
            // need next packet
            int r = ogg_stream_packetout(&m_pOpus->os, &m_pOpus->op);
            if (r == 0)
            {
                if (OpusReadPage(m_pDataStream, &m_pOpus->oy, &m_pOpus->og) < 0)
                    break;
                if (ogg_stream_pagein(&m_pOpus->os, &m_pOpus->og) != 0)
                    break;
                continue;
            }
            if (r < 0) continue; // hole
            // skip header packets
            if (m_pOpus->op.bytes >= 8 && memcmp(m_pOpus->op.packet, "OpusTags", 8) == 0)
                continue;
            if (m_pOpus->op.bytes >= 8 && memcmp(m_pOpus->op.packet, "OpusHead", 8) == 0)
                continue;
            int samples = opus_multistream_decode(m_pOpus->msdec, m_pOpus->op.packet, (opus_int32)m_pOpus->op.bytes,
                                                  m_pOpus->pcm, 960*6, 0);
            if (samples < 0) continue;
            m_pOpus->pcmLen = samples;
            m_pOpus->pcmOff = 0;
            // handle preskip
            if (m_pOpus->preskip > 0)
            {
                int skip = m_pOpus->preskip;
                if (skip > m_pOpus->pcmLen) skip = m_pOpus->pcmLen;
                m_pOpus->pcmOff += skip;
                m_pOpus->preskip -= skip;
                m_pOpus->pcmPos += skip;
                continue;
            }
            m_pOpus->pcmPos += samples;
        }
        return (long)total;
    }
#endif
    int bitstream = -1;
    unsigned long total = 0;

    while (total < size)
    {
        long read = ov_read(m_pOggFile, (char *)pBuffer + total, size - total, 0, 2, 1, &bitstream);

        if (read <= 0)
            break;
        total += read;
    }
    return total;
}

bool CAEVorbisDecoder::Initialise()
{
    bool bResult = false;

    m_pOggFile = new OggVorbis_File;
    if (ov_open_callbacks(m_pDataStream, m_pOggFile, NULL, 0, m_Callbacks) == 0)
    {
        m_pInfo = ov_info(m_pOggFile, -1);
        m_bInitialised = true;
        if (m_bCheckLength && GetStreamLengthMs() < MIN_STREAM_LENGTH_MS)
        {
            bResult = false;
            m_bInitialised = false;
        }
        else
        {
            bResult = true;
        }
        return bResult;
    }

    // Vorbis failed - try Ogg Opus.
    delete m_pOggFile;
    m_pOggFile = NULL;
#ifdef GTASA_HAVE_OPUS
    m_pDataStream->Seek(0, SEEK_SET);
    m_pOpus = new OpusStreamState;
    OpusStateInit(m_pOpus);
    // Read pages until we get OpusHead
    bool gotHead = false;
    for (int tries = 0; tries < 10 && !gotHead; tries++)
    {
        if (OpusReadPage(m_pDataStream, &m_pOpus->oy, &m_pOpus->og) < 0) break;
        if (ogg_stream_init(&m_pOpus->os, ogg_page_serialno(&m_pOpus->og)) != 0) break;
        m_pOpus->hasStream = true;
        if (ogg_stream_pagein(&m_pOpus->os, &m_pOpus->og) != 0) break;
        if (ogg_stream_packetout(&m_pOpus->os, &m_pOpus->op) == 1)
        {
            if (OpusParseHead(m_pOpus->op.packet, m_pOpus->op.bytes, m_pOpus))
            {
                gotHead = true;
                // consume OpusTags
                for (int t = 0; t < 10; t++)
                {
                    int r = ogg_stream_packetout(&m_pOpus->os, &m_pOpus->op);
                    if (r == 1) break; // got tags packet
                    if (r < 0) break;
                    if (OpusReadPage(m_pDataStream, &m_pOpus->oy, &m_pOpus->og) < 0) break;
                    ogg_stream_pagein(&m_pOpus->os, &m_pOpus->og);
                }
            }
        }
        if (!gotHead) { ogg_stream_clear(&m_pOpus->os); m_pOpus->hasStream = false; }
    }
    if (gotHead)
    {
        // Scan last Ogg page for granule position (total PCM samples).
        ogg_int64_t lastGranule = -1;
        long endPos = m_pDataStream->Seek(0, SEEK_END);
        long scanStart = endPos > 65536 ? endPos - 65536 : 0;
        m_pDataStream->Seek(scanStart, SEEK_SET);
        {
            ogg_sync_state oy2;
            ogg_page og2;
            ogg_sync_init(&oy2);
            for (;;)
            {
                int rr = ogg_sync_pageout(&oy2, &og2);
                if (rr == 1)
                {
                    ogg_int64_t gp = ogg_page_granulepos(&og2);
                    if (gp >= 0)
                        lastGranule = gp;
                    continue;
                }
                char *buf = ogg_sync_buffer(&oy2, 4096);
                if (!buf) break;
                long n = m_pDataStream->FillBuffer(buf, 4096);
                if (n <= 0) break;
                ogg_sync_wrote(&oy2, n);
            }
            ogg_sync_clear(&oy2);
        }
        // Rewind and re-parse headers to be at audio data start.
        m_pDataStream->Seek(0, SEEK_SET);
        OpusStateClear(m_pOpus);
        OpusStateInit(m_pOpus);
        bool gotHead2 = false;
        for (int tries = 0; tries < 10 && !gotHead2; tries++)
        {
            if (OpusReadPage(m_pDataStream, &m_pOpus->oy, &m_pOpus->og) < 0) break;
            if (ogg_stream_init(&m_pOpus->os, ogg_page_serialno(&m_pOpus->og)) != 0) break;
            m_pOpus->hasStream = true;
            if (ogg_stream_pagein(&m_pOpus->os, &m_pOpus->og) != 0) break;
            if (ogg_stream_packetout(&m_pOpus->os, &m_pOpus->op) == 1)
            {
                if (OpusParseHead(m_pOpus->op.packet, m_pOpus->op.bytes, m_pOpus))
                {
                    gotHead2 = true;
                    for (int t = 0; t < 10; t++)
                    {
                        int r = ogg_stream_packetout(&m_pOpus->os, &m_pOpus->op);
                        if (r == 1) break;
                        if (r < 0) break;
                        if (OpusReadPage(m_pDataStream, &m_pOpus->oy, &m_pOpus->og) < 0) break;
                        ogg_stream_pagein(&m_pOpus->os, &m_pOpus->og);
                    }
                }
            }
            if (!gotHead2) { ogg_stream_clear(&m_pOpus->os); m_pOpus->hasStream = false; }
        }
        if (gotHead2)
        {
            if (lastGranule > (ogg_int64_t)m_pOpus->preskip)
                m_pOpus->pcmTotal = lastGranule - m_pOpus->preskip;
            m_bInitialised = true;
            if (m_bCheckLength && GetStreamLengthMs() < MIN_STREAM_LENGTH_MS && GetStreamLengthMs() > 0)
            {
                bResult = false;
                m_bInitialised = false;
            }
            else
            {
                bResult = true;
            }
            return bResult;
        }
        gotHead = false;
    }
    OpusStateClear(m_pOpus);
    delete m_pOpus;
    m_pOpus = NULL;
#endif
    return false;
}

long CAEVorbisDecoder::GetSampleRate()
{
    if (!m_bInitialised)
        return -1;
#ifdef GTASA_HAVE_OPUS
    if (m_pOpus)
        return m_pOpus->sampleRate;
#endif
    return m_pInfo->rate;
}

size_t vorbisReadCB(void *ptr, size_t size, size_t nmemb, void *datasource)
{
    if (!datasource)
        return 0;
    return ((CAEDataStream *)datasource)->FillBuffer(ptr, size * nmemb) / size;
}

int vorbisSeekCB(void *datasource, ogg_int64_t offset, int whence)
{
    if (!datasource)
        return -1;
    return ((CAEDataStream *)datasource)->Seek((long)offset, whence);
}

#pragma warning(disable : 4715)
// the original returns nothing after the close: its result is what Close leaves in eax
int vorbisCloseCB(void *datasource)
{
    if (!datasource)
        return -1;
    ((CAEDataStream *)datasource)->Close();
    return 0;
}

long vorbisTellCB(void *datasource)
{
    if (!datasource)
        return -1;
    return ((CAEDataStream *)datasource)->GetCurrentPosition();
}

long CAEVorbisDecoder::GetStreamLengthMs()
{
    if (!m_bInitialised)
        return -1;
#ifdef GTASA_HAVE_OPUS
    if (m_pOpus)
    {
        if (m_pOpus->pcmTotal > 0)
            return (long)(m_pOpus->pcmTotal * 1000.0 / 48000.0);
        // Unknown total: return a large value so length checks pass (not MIN_STREAM_LENGTH_MS failure)
        return 600000; // 10 min fallback
    }
#endif
    return ov_time_total(m_pOggFile, -1) * 1000.0;
}

long CAEVorbisDecoder::GetStreamPlayTimeMs()
{
    if (!m_bInitialised)
        return -1;
#ifdef GTASA_HAVE_OPUS
    if (m_pOpus)
        return (long)((m_pOpus->pcmPos - m_pOpus->pcmOff) * 1000.0 / 48000.0);
#endif
    return ov_time_tell(m_pOggFile) * 1000.0;
}

void CAEVorbisDecoder::SetCursor(unsigned long ms)
{
    if (!m_bInitialised)
        return;
#ifdef GTASA_HAVE_OPUS
    if (m_pOpus)
    {
        // Simple seek: reset to start and decode+discard until target position.
        ogg_int64_t target = (ogg_int64_t)ms * 48000 / 1000;
        if (target < m_pOpus->pcmPos)
        {
            // need to restart from beginning
            m_pDataStream->Seek(0, SEEK_SET);
            OpusStateClear(m_pOpus);
            OpusStateInit(m_pOpus);
            // re-read headers
            bool gotHead = false;
            for (int tries = 0; tries < 10 && !gotHead; tries++)
            {
                if (OpusReadPage(m_pDataStream, &m_pOpus->oy, &m_pOpus->og) < 0) return;
                if (ogg_stream_init(&m_pOpus->os, ogg_page_serialno(&m_pOpus->og)) != 0) return;
                m_pOpus->hasStream = true;
                if (ogg_stream_pagein(&m_pOpus->os, &m_pOpus->og) != 0) return;
                if (ogg_stream_packetout(&m_pOpus->os, &m_pOpus->op) == 1)
                {
                    if (OpusParseHead(m_pOpus->op.packet, m_pOpus->op.bytes, m_pOpus))
                    {
                        gotHead = true;
                        for (int t = 0; t < 10; t++)
                        {
                            int r = ogg_stream_packetout(&m_pOpus->os, &m_pOpus->op);
                            if (r == 1) break;
                            if (r < 0) break;
                            if (OpusReadPage(m_pDataStream, &m_pOpus->oy, &m_pOpus->og) < 0) return;
                            ogg_stream_pagein(&m_pOpus->os, &m_pOpus->og);
                        }
                    }
                }
                if (!gotHead) { ogg_stream_clear(&m_pOpus->os); m_pOpus->hasStream = false; }
            }
            if (!gotHead) return;
        }
        // decode and discard until target
        unsigned char discard[4096];
        while (m_pOpus->pcmPos < target)
        {
            long n = FillBuffer(discard, sizeof(discard));
            if (n <= 0) break;
        }
        return;
    }
#endif
    ov_time_seek(m_pOggFile, ms / 1000.0f);
}
