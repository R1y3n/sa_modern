#!/usr/bin/env python3
import os, struct, sys, ctypes, ctypes.util, math
import numpy as np

# --- format (must match AEPCBankLoader.cpp) ---
SFXO_MAGIC = 0x4F584653  # 'SFXO'
SFXO_VERSION = 1
SFX_BANK_MAX_SOUNDS = 400

# tSound: int32 BankOffset, int32 LoopStartOffset, uint16 Frequency, int16 Headroom
TSOUND = struct.Struct('<iiHh')
OPUS_ENTRY = struct.Struct('<IIIHH')  # compOffset, compSize, pcmSize, opusRate, frameSamples
OPUS_HDR = struct.Struct('<IHH')  # magic, version, numSounds

OPUS_RATES = [8000, 12000, 16000, 24000, 48000]

def pick_opus_rate(freq):
    return min(OPUS_RATES, key=lambda r: (abs(r - freq), r))

# --- libopus via ctypes ---
lib = ctypes.CDLL(ctypes.util.find_library('opus') or 'libopus.so.0')
lib.opus_encoder_create.argtypes = [ctypes.c_int32, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
lib.opus_encoder_create.restype = ctypes.c_void_p
lib.opus_encode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int16), ctypes.c_int, ctypes.c_char_p, ctypes.c_int32]
lib.opus_encode.restype = ctypes.c_int32
lib.opus_encoder_destroy.argtypes = [ctypes.c_void_p]
lib.opus_encoder_destroy.restype = None
lib.opus_encoder_ctl.restype = ctypes.c_int32
OPUS_SET_BITRATE_REQUEST = 4002
OPUS_APPLICATION_AUDIO = 2049

def set_bitrate(enc, bitrate):
    return lib.opus_encoder_ctl(enc, OPUS_SET_BITRATE_REQUEST, ctypes.c_int32(bitrate))

def resample_linear(pcm16, src_rate, dst_rate):
    if src_rate == dst_rate:
        return pcm16
    n = len(pcm16)
    if n == 0:
        return pcm16
    out_n = int(math.ceil(n * dst_rate / src_rate))
    # linear interpolation via numpy
    src_pos = np.arange(out_n, dtype=np.float64) * (n / out_n)
    idx = np.floor(src_pos).astype(np.int32)
    frac = src_pos - idx
    idx1 = np.minimum(idx + 1, n - 1)
    idx0 = np.minimum(idx, n - 1)
    s0 = pcm16[idx0].astype(np.float64)
    s1 = pcm16[idx1].astype(np.float64)
    out = np.clip(np.round(s0 + (s1 - s0) * frac), -32768, 32767).astype(np.int16)
    return out

def encode_sound(pcm_bytes, orig_freq, bitrate=24000):
    if orig_freq <= 0 or len(pcm_bytes) < 2:
        return b'', 12000, 240, len(pcm_bytes)
    n_samples = len(pcm_bytes) // 2
    pcm = np.frombuffer(pcm_bytes[:n_samples*2], dtype=np.int16).copy()
    opus_rate = pick_opus_rate(orig_freq)
    pcm_rs = resample_linear(pcm, orig_freq, opus_rate)
    frame_samples = opus_rate // 50  # 20ms
    n_rs = len(pcm_rs)
    pad = (frame_samples - (n_rs % frame_samples)) % frame_samples
    if pad:
        pcm_rs = np.pad(pcm_rs, (0, pad), mode='constant')
        n_rs = len(pcm_rs)
    err = ctypes.c_int(0)
    enc = lib.opus_encoder_create(opus_rate, 1, OPUS_APPLICATION_AUDIO, ctypes.byref(err))
    if not enc or err.value != 0:
        raise RuntimeError('opus_encoder_create failed: %s' % err.value)
    set_bitrate(enc, bitrate)
    out = bytearray()
    max_pkt = 4000
    buf = ctypes.create_string_buffer(max_pkt)
    for off in range(0, n_rs, frame_samples):
        frame = np.ascontiguousarray(pcm_rs[off:off+frame_samples], dtype=np.int16)
        nb = lib.opus_encode(enc, frame.ctypes.data_as(ctypes.POINTER(ctypes.c_int16)), frame_samples, buf, max_pkt)
        if nb < 0:
            lib.opus_encoder_destroy(enc)
            raise RuntimeError('opus_encode failed: %s' % nb)
        out += struct.pack('<H', nb)
        out += buf.raw[:nb]
    lib.opus_encoder_destroy(enc)
    return bytes(out), opus_rate, frame_samples, n_samples * 2

def convert_bank(bank_data, pcm_total_size, bitrate=24000):
    # bank_data is the full on-disk bank: [tBankHeader][PCM payload]
    hdr_size = 4 + SFX_BANK_MAX_SOUNDS * TSOUND.size
    if len(bank_data) < hdr_size:
        return None
    numSounds = struct.unpack_from('<h', bank_data, 0)[0]
    if numSounds < 0 or numSounds > SFX_BANK_MAX_SOUNDS:
        return None
    sounds = []
    for i in range(SFX_BANK_MAX_SOUNDS):
        off = 4 + i * TSOUND.size
        sounds.append(list(TSOUND.unpack_from(bank_data, off)))
    pcm_payload = bank_data[hdr_size:hdr_size + pcm_total_size]

    pcm_sizes = [0] * SFX_BANK_MAX_SOUNDS
    for i in range(numSounds):
        bankOff = sounds[i][0]
        if i + 1 < numSounds:
            sz = sounds[i+1][0] - bankOff
        else:
            sz = pcm_total_size - bankOff
        if sz < 0: sz = 0
        pcm_sizes[i] = sz

    comp_entries = [(0,0,0,12000,240)] * SFX_BANK_MAX_SOUNDS
    out = bytearray()
    out += OPUS_HDR.pack(SFXO_MAGIC, SFXO_VERSION, numSounds)
    # sounds table (PCM metadata unchanged)
    for i in range(SFX_BANK_MAX_SOUNDS):
        out += TSOUND.pack(*sounds[i])
    # placeholder comp table
    comp_table_off = len(out)
    for i in range(SFX_BANK_MAX_SOUNDS):
        out += OPUS_ENTRY.pack(0,0,0,12000,240)

    for i in range(numSounds):
        bankOff = sounds[i][0]
        sz = pcm_sizes[i]
        freq = sounds[i][2]
        if sz <= 0 or freq <= 0 or bankOff < 0:
            comp_entries[i] = (0,0,0,12000,240)
            continue
        end = bankOff + sz
        pcm_bytes = pcm_payload[bankOff:end]
        if len(pcm_bytes) < sz:
            pcm_bytes = pcm_bytes + b'\x00'*(sz-len(pcm_bytes))
        comp, opus_rate, frame_samples, pcm_size = encode_sound(pcm_bytes, freq, bitrate)
        comp_off = len(out)
        out += comp
        comp_entries[i] = (comp_off, len(comp), pcm_size, opus_rate, frame_samples)

    # patch comp table
    for i in range(SFX_BANK_MAX_SOUNDS):
        off = comp_table_off + i * OPUS_ENTRY.size
        out[off:off+OPUS_ENTRY.size] = OPUS_ENTRY.pack(*comp_entries[i])
    return bytes(out)

def read_pak_names(pakfiles_path, sfx_dir):
    raw = open(pakfiles_path,'rb').read()
    # Try fixed struct (52 bytes: char[9] + uint32[10])
    entry_size = 52
    names = []
    if len(raw) % entry_size == 0 and 0 < len(raw)//entry_size < 50:
        for i in range(len(raw)//entry_size):
            name = raw[i*entry_size:i*entry_size+9].split(b'\x00')[0].decode('ascii',errors='ignore')
            if name:
                names.append(name)
    if not names:
        names = [n.decode('ascii',errors='ignore') for n in raw.replace(b'\r',b'').split(b'\x00') if n.strip()]
    # Validate against actual files
    existing = [n for n in names if os.path.exists(os.path.join(sfx_dir, n))]
    if existing:
        return names
    # fallback: use directory listing in expected order
    return names

def main():
    audio_dir = sys.argv[1] if len(sys.argv) > 1 else 'audio'
    bitrate = int(sys.argv[2]) if len(sys.argv) > 2 else 24000
    out_dir_arg = sys.argv[3] if len(sys.argv) > 3 else None
    config = os.path.join(audio_dir, 'CONFIG')
    sfx_dir = os.path.join(audio_dir, 'SFX')
    pakfiles_path = os.path.join(config, 'PakFiles.dat')
    banklkup_path = os.path.join(config, 'BankLkup.dat')

    names = read_pak_names(pakfiles_path, sfx_dir)
    print('pak names:', names)

    banklkup = open(banklkup_path,'rb').read()
    entries = []
    for i in range(len(banklkup)//12):
        pack, offset, numbytes = struct.unpack_from('<B3xII', banklkup, i*12)
        entries.append([pack, offset, numbytes])
    print('banks:', len(entries))

    import mmap
    pak_data = {}
    pak_files = {}
    for i,name in enumerate(names):
        path = os.path.join(sfx_dir, name)
        if os.path.exists(path):
            f = open(path,'rb')
            pak_files[i] = f
            pak_data[i] = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
            print('mapped', name, len(pak_data[i]))
        else:
            print('MISSING', name, '(skipping)')

    new_paks = {i: bytearray() for i in range(len(names))}
    new_entries = []
    total_old = 0
    total_new = 0
    for idx,(pack, offset, numbytes) in enumerate(entries):
        if pack not in pak_data:
            new_entries.append((pack, offset, numbytes))
            continue
        hdr_size = 4 + SFX_BANK_MAX_SOUNDS * TSOUND.size
        bank = pak_data[pack][offset:offset + hdr_size + numbytes]
        total_old += len(bank)
        new_bank = convert_bank(bank, numbytes, bitrate)
        # Always keep BankLkup.NumBytes = PCM payload size (original meaning).
        # The loader uses it for last-sound size calc and for read sizing.
        new_lkup_numbytes = numbytes
        if new_bank is None:
            new_bank = bank
        new_offset = len(new_paks[pack])
        new_paks[pack] += new_bank
        # pad to 2048 sector boundary
        pad = (2048 - (len(new_paks[pack]) % 2048)) % 2048
        if pad:
            new_paks[pack] += b'\x00' * pad
        new_entries.append((pack, new_offset, new_lkup_numbytes))
        total_new += len(new_bank)
        if (idx+1) % 50 == 0:
            print(f'  {idx+1}/{len(entries)} banks, {total_old/1024/1024:.1f}MB -> {total_new/1024/1024:.1f}MB ({total_new*100/max(1,total_old):.1f}%)', flush=True)

    print(f'DONE {len(entries)} banks: {total_old/1024/1024:.1f}MB -> {total_new/1024/1024:.1f}MB ({total_new*100/max(1,total_old):.1f}%)')

    out_dir = out_dir_arg or os.path.join(audio_dir, 'SFX_OPUS')
    os.makedirs(out_dir, exist_ok=True)
    for i,name in enumerate(names):
        out_path = os.path.join(out_dir, name)
        open(out_path, 'wb').write(new_paks[i])
        print('wrote', name, len(new_paks[i]))
    # write new banklkup
    out_bl = bytearray()
    for pack, offset, numbytes in new_entries:
        out_bl += struct.pack('<B3xII', pack, offset, numbytes)
    open(os.path.join(out_dir, 'BankLkup.dat'), 'wb').write(out_bl)
    print('wrote BankLkup.dat', len(out_bl))

if __name__ == '__main__':
    main()
