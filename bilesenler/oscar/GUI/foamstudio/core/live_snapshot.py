"""Windows page-file backed solver snapshots; never reads case result files."""
from __future__ import annotations

import ctypes
import mmap
import struct

import pyvista as pv
from vtkmodules.vtkIOLegacy import vtkDataSetReader


def open_mapping(token: str, rank: int, size: int = 16):
    name = f"Local\\OSCAR-{token}-{rank}"
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenFileMappingW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
    kernel.OpenFileMappingW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenFileMappingW(0x0006, False, name)
    if not handle:
        raise OSError(ctypes.get_last_error(), f"Solver snapshot is unavailable: rank {rank}")
    try:
        return mmap.mmap(-1, size, tagname=name, access=mmap.ACCESS_WRITE)
    finally:
        kernel.CloseHandle(handle)


def send_command(token: str, command: int):
    if command not in (1, 2):
        raise ValueError('Unknown live solver command')
    with open_mapping(token, 0) as mapping:
        struct.pack_into('<I', mapping, 8, command)


def decode_records(mapping):
    size = struct.unpack_from('<Q', mapping)[0]
    if size != len(mapping):
        raise ValueError('Incomplete live snapshot')
    offset = 16
    while offset < size:
        if size-offset < 16:
            raise ValueError('Truncated snapshot record')
        nname, ndata = struct.unpack_from('<QQ', mapping, offset)
        offset += 16
        if not nname or nname > 4096 or ndata > 2147483647 or offset+nname+ndata > size:
            raise ValueError('Invalid snapshot record lengths')
        name = mapping[offset:offset+nname].decode('utf-8')
        offset += nname
        reader = vtkDataSetReader()
        reader.ReadFromInputStringOn()
        reader.ReadAllFieldsOn()
        reader.SetBinaryInputString(mapping[offset:offset+ndata], ndata)
        reader.Update()
        if reader.GetErrorCode() or reader.GetOutput() is None:
            raise ValueError(f'Invalid VTK snapshot: {name}')
        yield name, pv.wrap(reader.GetOutput())
        offset += ndata


def read_snapshot(case_dir, token, ranks, time):
    from ..ui.graphics import CaseData
    if ranks < 1 or ranks > 1024:
        raise ValueError('Invalid live snapshot rank count')
    data = CaseData(case_dir)
    data.time = time
    data.times = [time]
    data.decomposed = ranks > 1
    data.solver_pids = []
    volumes, patches = [], {}
    for rank in range(ranks):
        with open_mapping(token, rank) as header:
            size = struct.unpack_from('<Q', header)[0]
            data.solver_pids.append(struct.unpack_from('<I', header, 12)[0])
        if size < 16:
            raise ValueError('Invalid live snapshot size')
        with open_mapping(token, rank, size) as mapping:
            got_volume = False
            for name, block in decode_records(mapping):
                if name == 'internal':
                    volumes.append(block)
                    got_volume = True
                elif name.startswith('patch/'):
                    patches.setdefault(name[6:], []).append(block)
                elif name.startswith('cloud/') and block.n_points:
                    key = name[6:] if ranks == 1 else f'processor{rank}/{name[6:]}'
                    data.clouds[key] = block
            if not got_volume:
                raise ValueError(f'Missing volume in rank {rank} snapshot')
    # No point welding across processor interfaces: preserves discontinuities
    # and avoids a costly tolerance-based merge on large decomposed cases.
    data.internal = (volumes[0] if ranks == 1 else pv.MultiBlock(volumes).combine(merge_points=False))
    data.patches = {name: blocks[0] if len(blocks) == 1 else blocks[0].append_polydata(*blocks[1:])
                    for name, blocks in patches.items()}
    data.internal = data.internal.cell_data_to_point_data(pass_cell_data=True)
    data.patches = {name: block.cell_data_to_point_data(pass_cell_data=True)
                    for name, block in data.patches.items()}
    for block in [data.internal, *data.patches.values()]:
        data.fields.update(block.cell_data.keys())
    return data
