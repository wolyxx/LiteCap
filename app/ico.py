# запасной путь для QIcon: в собранном exe может не быть плагина qico
import struct

PNG = b"\x89PNG"
ENTRY = 16


def entries(path):
    data = path.read_bytes()
    if len(data) < 6:
        return []
    reserved, kind, count = struct.unpack_from("<HHH", data, 0)
    if reserved != 0 or kind != 1:
        return []
    found = []
    for index in range(count):
        offset = 6 + index * ENTRY
        if offset + ENTRY > len(data):
            break
        width, height, _colors, _holes, _planes, _bits, size, start = struct.unpack_from(
            "<BBBBHHII", data, offset)
        if start + size > len(data) or data[start:start + 4] != PNG:
            continue                       # BMP-запись: её читаем только через QIcon
        found.append((width or 256, height or 256, data[start:start + size]))
    return sorted(found, key=lambda item: item[0])
