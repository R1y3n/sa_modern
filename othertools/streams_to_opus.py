#!/usr/bin/env python3
import os, struct, sys, subprocess, tempfile

HEADER_SIZE = 8068  # tTrackHeader (1000*8 + 8*8 + 2, padded to 4)

temp = bytes([0xea,0x3b,0xc6,0xa2,0x9e,0xad,0x12,0xf4,0x40,0xb9,0xdd,0x28,0x91,0xe5,0xf1,0xfe])
KEY = bytes([temp[i] ^ i for i in range(16)])

def transform(buf, offset):
    out = bytearray(buf)
    k = KEY
    for i in range(len(out)):
        out[i] ^= k[(offset + i) & 15]
    return bytes(out)

def read_pak_names(path):
    raw = open(path,'rb').read()
    names = []
    for i in range(len(raw)//16):
        name = raw[i*16:i*16+9].split(b'\x00')[0].decode('ascii',errors='ignore')
        names.append(name)
    return names

def transcode_to_opus(ogg_bytes, bitrate='64k'):
    # ogg_bytes is decrypted ogg vorbis
    with tempfile.TemporaryDirectory() as td:
        inp = os.path.join(td, 'in.ogg')
        outp = os.path.join(td, 'out.ogg')
        open(inp,'wb').write(ogg_bytes)
        r = subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',inp,
                            '-c:a','libopus','-b:a',bitrate,'-vbr','on','-application','audio',
                            outp], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if r.returncode != 0 or not os.path.exists(outp) or os.path.getsize(outp) == 0:
            # fallback: try opusenc
            r2 = subprocess.run(['opusenc','--bitrate',bitrate.replace('k',''),'--quiet',inp,outp],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if r2.returncode != 0 or not os.path.exists(outp) or os.path.getsize(outp) == 0:
                return None
        return open(outp,'rb').read()

def main():
    audio_dir = sys.argv[1] if len(sys.argv) > 1 else 'audio'
    bitrate = sys.argv[2] if len(sys.argv) > 2 else '64k'
    out_dir = sys.argv[3] if len(sys.argv) > 3 else os.path.join(audio_dir, 'STREAMS_OPUS')

    config = os.path.join(audio_dir, 'CONFIG')
    streams_dir = os.path.join(audio_dir, 'streams')
    names = read_pak_names(os.path.join(config, 'StrmPaks.dat'))
    print('paks:', names)

    trak = open(os.path.join(config, 'TrakLkup.dat'),'rb').read()
    entries = []
    for i in range(len(trak)//12):
        pack,off,ln = struct.unpack_from('<B3xII', trak, i*12)
        entries.append([pack,off,ln])
    print('tracks:', len(entries))

    # map pak index -> list of track indices
    pak_tracks = {}
    for i,(pack,off,ln) in enumerate(entries):
        pak_tracks.setdefault(pack, []).append(i)

    # read pak data (mmap-like)
    pak_data = {}
    for i,name in enumerate(names):
        if not name:
            continue
        path = os.path.join(streams_dir, name)
        if os.path.exists(path):
            pak_data[i] = open(path,'rb').read()
            print('read', name, len(pak_data[i]))

    new_paks = {}
    new_entries = [None] * len(entries)
    total_old = 0
    total_new = 0
    errors = 0

    os.makedirs(out_dir, exist_ok=True)

    for pack_idx in sorted(pak_tracks.keys()):
        if pack_idx not in pak_data:
            # copy entries as-is
            for ti in pak_tracks[pack_idx]:
                new_entries[ti] = entries[ti]
            continue
        name = names[pack_idx] if pack_idx < len(names) else None
        out = bytearray()
        tracks = pak_tracks[pack_idx]
        # sort by original offset to be nice (not required)
        tracks_sorted = sorted(tracks, key=lambda ti: entries[ti][1])
        for n,ti in enumerate(tracks_sorted):
            pack,off,ln = entries[ti]
            raw = pak_data[pack_idx][off:off+ln]
            total_old += len(raw)
            dec = transform(raw, off)  # decrypt using file offset as virtualOffset
            if len(dec) < HEADER_SIZE:
                # keep as-is but re-encrypt for new offset
                new_off = len(out)
                new_track_enc = transform(dec, new_off)
                out += new_track_enc
                pad = (16 - (len(out) % 16)) % 16
                if pad:
                    out += b'\x00' * pad
                new_entries[ti] = [pack, new_off, ln]
                total_new += len(dec)
                continue
            header = bytearray(dec[:HEADER_SIZE])
            ogg_payload = dec[HEADER_SIZE:]
            opus_payload = transcode_to_opus(ogg_payload, bitrate)
            if opus_payload is None:
                print('  WARN: transcode failed for track', ti, 'pack', name, '- keeping original')
                errors += 1
                opus_payload = ogg_payload
            new_track_dec = bytes(header) + opus_payload
            # patch header stream sizes if they matched total
            new_total = len(new_track_dec)
            numStreams = struct.unpack_from('<h', new_track_dec, 8064)[0]
            if 0 < numStreams <= 8:
                patched = bytearray(new_track_dec)
                for si in range(numStreams):
                    o = 8000 + si*8
                    old_sz = struct.unpack_from('<I', patched, o)[0]
                    if old_sz == ln:
                        struct.pack_into('<I', patched, o, new_total)
                    elif old_sz == len(ogg_payload):
                        struct.pack_into('<I', patched, o, len(opus_payload))
                new_track_dec = bytes(patched)
            new_off = len(out)
            new_track_enc = transform(new_track_dec, new_off)
            out += new_track_enc
            # pad to 16-byte alignment
            pad = (16 - (len(out) % 16)) % 16
            if pad:
                out += b'\x00' * pad
            new_entries[ti] = [pack, new_off, len(new_track_dec)]
            total_new += len(new_track_dec)
            if (n+1) % 50 == 0:
                print(f'  {name}: {n+1}/{len(tracks_sorted)} tracks, {total_old/1024/1024:.1f}MB -> {total_new/1024/1024:.1f}MB', flush=True)
        new_paks[pack_idx] = bytes(out)
        print(f'pak {name}: {len(tracks_sorted)} tracks, {len(pak_data[pack_idx])/1024/1024:.1f}MB -> {len(out)/1024/1024:.1f}MB')

    # handle entries not assigned (shouldn't happen)
    for i,e in enumerate(new_entries):
        if e is None:
            new_entries[i] = entries[i]

    print(f'DONE tracks={len(entries)} errors={errors} {total_old/1024/1024:.1f}MB -> {total_new/1024/1024:.1f}MB ({total_new*100/max(1,total_old):.1f}%)')
    # write
    for i,name in enumerate(names):
        if not name: continue
        if i in new_paks:
            open(os.path.join(out_dir, name), 'wb').write(new_paks[i])
            print('wrote', name, len(new_paks[i]))
        elif i in pak_data:
            # unchanged
            open(os.path.join(out_dir, name), 'wb').write(pak_data[i])
            print('copied', name)
    # write TrakLkup
    out_t = bytearray()
    for pack,off,ln in new_entries:
        out_t += struct.pack('<B3xII', pack, off, ln)
    open(os.path.join(out_dir, 'TrakLkup.dat'), 'wb').write(out_t)
    print('wrote TrakLkup.dat', len(out_t))

if __name__ == '__main__':
    main()
