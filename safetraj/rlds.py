# 从只读 TFRecord 分片提取状态、指令和两路 JPEG，按需读取图像字节。
"""Read only the TF Example fields used by SafeTraj from local RLDS shards."""
import mmap
import os
from pathlib import Path
from struct import iter_unpack, unpack_from


def add_rlds_argument(parser):
    # 两个入口共用同一选项；显式目录优先于环境变量，旧参数名仍可使用。
    default_dir = os.environ.get("SAFETRAJ_RLDS_DIR") or None
    parser.add_argument(
        "--rlds-dir", "--source-root", dest="source_root", metavar="DIR", type=Path,
        default=default_dir, required=default_dir is None,
        help="Directory containing the four libero_*_no_noops folders (env: SAFETRAJ_RLDS_DIR)",
    )


def varint(buffer, offset, end):
    # 在 [offset, end) 内读取变长整数，并返回下一字段的起点。
    value = 0
    shift = 0
    while offset < end and shift < 70:
        byte = buffer[offset]
        offset += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, offset
        shift += 7
    raise ValueError("Invalid protobuf varint")


def fields(buffer, start, end):
    # 返回字段号和内容的半开字节区间；遍历时可直接跳过整张 JPEG。
    while start < end:
        tag, start = varint(buffer, start, end)
        if tag & 7 != 2:
            raise ValueError(f"Unexpected protobuf wire type {tag & 7}")
        size, start = varint(buffer, start, end)
        stop = start + size
        if stop > end:
            raise ValueError("Protobuf field exceeds record boundary")
        yield tag >> 3, start, stop
        start = stop


def single(buffer, bounds, expected_tag):
    (tag, start, end), = fields(buffer, *bounds)
    if tag != expected_tag:
        raise ValueError(f"Expected protobuf field {expected_tag}, got {tag}")
    return start, end


class Episode:
    def __init__(self, buffer, start, end):
        # 只索引这一条 Example 的字段范围；读取视图的生命周期与分片映射相同。
        self.buffer = buffer
        self.entries = {}
        for tag, left, right in fields(buffer, *single(buffer, (start, end), 1)):
            if tag != 1:
                raise ValueError("Malformed tf.train.Features")
            parts = {t: (a, b) for t, a, b in fields(buffer, left, right)}
            a, b = parts[1]
            self.entries[buffer[a:b].decode()] = parts[2]

    def states(self):
        # 每步由 8 个小端 float32 组成：位置、轴角和两个手指的关节位置。
        packed = single(self.buffer, self.entries["steps/observation/state"], 2)
        start, end = single(self.buffer, packed, 1)
        return list(iter_unpack("<8f", self.buffer[start:end]))

    def joints(self):
        """Seven measured joint angles per retained step, in radians."""
        packed = single(self.buffer, self.entries["steps/observation/joint_state"], 2)
        start, end = single(self.buffer, packed, 1)
        return list(iter_unpack("<7f", self.buffer[start:end]))

    def byte_ranges(self, key):
        bounds = single(self.buffer, self.entries[key], 1)
        for tag, start, end in fields(self.buffer, *bounds):
            if tag != 1:
                raise ValueError(f"Malformed BytesList for {key}")
            yield start, end

    def task_prompt(self):
        a, b = next(self.byte_ranges("steps/language_instruction"))
        return self.buffer[a:b].decode("utf-8")

    def images(self, name):
        for start, end in self.byte_ranges("steps/observation/" + name):
            yield self.buffer[start:end]


def read_episodes(root: Path, suite, limit):
    # root 包含所有套件，limit 是当前套件的轨迹上限，None 表示读完整个套件。
    directory = root / f"libero_{suite}_no_noops" / "1.0.0"
    shards = sorted(directory.glob("*.tfrecord-*"))
    if not shards:
        raise FileNotFoundError(f"No train shards in {directory}")
    count = 0
    for shard in shards:
        with shard.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as buffer:
            cursor = 0
            index = 0
            while cursor < len(buffer):
                if cursor + 12 > len(buffer):
                    raise ValueError(f"Truncated TFRecord header in {shard}")
                length, = unpack_from("<Q", buffer, cursor)
                # TFRecord 包含 8 字节长度、4 字节长度校验、内容和 4 字节内容校验。
                start = cursor + 12
                end = start + length
                if end + 4 > len(buffer):
                    raise ValueError(f"Truncated record in {shard} at {cursor}")
                # 分片内序号从 0 开始，改变抽样上限不影响已导入轨迹的键。
                key = f"{suite}/1.0.0/train/{shard.name}/{index}"
                yield key, Episode(buffer, start, end)
                count += 1
                if limit is not None and count >= limit:
                    return
                index += 1
                cursor = end + 4
