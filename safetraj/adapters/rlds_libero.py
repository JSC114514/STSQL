"""LIBERO/OpenVLA RLDS: validated numeric release, static MuJoCo scenes, raw dual RGB."""
from dataclasses import asdict
from hashlib import sha256
import json
import shutil

from .base import DatasetMetadata, NormalizedDataset, sql_text

METADATA = DatasetMetadata("libero", "LIBERO no_noops", "RLDS", "1.0.0", "train", True, 20,
                           "MuJoCo world coordinates, metres. Scene assets describe reference initial state.")
WINE = ("goal", "37a511c614c8eb829e71")
CLASSIC_ID = "spatial/1.0.0/train/libero_spatial-train.tfrecord-00000-of-00016/0"
CLASSIC_BOX = (-0.25, 0.05, -0.15, 0.15, 0.85, 1.10)
SUITE_PRIORITY = ("goal", "object", "spatial", "10")


CALIBRATION = {"episode_id": CLASSIC_ID, "bounds": CLASSIC_BOX, "min_step_disp": .010}


def legacy_descriptor():
    """Metadata shim for immutable catalogues created before dataset registration."""
    return dict(asdict(METADATA),is_default=True,calibration_preset=CALIBRATION,
                preset_suite_order=SUITE_PRIORITY, episode_key_note="suite/version/split/shard/zero_based_record")


class LiberoAdapter:
    metadata = METADATA

    def __init__(self, published, rlds_root):
        self.published, self.rlds_root = published.resolve(), rlds_root.resolve()

    def prepare(self, conn, assets):
        from ..ingest import encode, ffmpeg_path
        from ..release_io import sha256_file
        from ..rlds import read_episodes

        conn.execute(f"ATTACH {sql_text(self.published/'safetraj.duckdb')} AS source_libero (READ_ONLY)")
        report = json.loads((self.published/'build_report.json').read_text())
        if sha256_file(self.published/'safetraj.duckdb') != report['database_sha256']:
            raise ValueError("LIBERO source database does not match its release")
        # Physical copies keep staging independent of the running release (including its inodes).
        for directory in ["media", "scenes", "robot"]:
            source = self.published/directory
            if source.is_dir():
                shutil.copytree(source, assets/directory, dirs_exist_ok=True)
        media = assets/'media'
        wine = conn.execute("SELECT episode_id,num_frames,has_video,task_prompt FROM source_libero.episodes "
                            "WHERE suite=? AND task_id=? ORDER BY episode_id", list(WINE)).fetchall()
        if len(wine) != 36:
            raise ValueError("Unexpected wine task in frozen RLDS catalogue")
        missing = {eid: (n, prompt) for eid,n,video,prompt in wine if not video}
        ff = ffmpeg_path()
        added = []
        previous = assets / "build_report.json"
        old_media = {}
        if previous.is_file():
            old_media = {eid:(path,digest) for eid,path,digest in
                         json.loads(previous.read_text()).get("libero_added_media",[])}
        for episode_id, episode in read_episodes(self.rlds_root, WINE[0], None):
            if episode_id not in missing:
                continue
            n, prompt = missing.pop(episode_id)
            if episode.task_prompt() != prompt or len(episode.states()) != n:
                raise ValueError(f"Raw RLDS source mismatch: {episode_id}")
            name = sha256(episode_id.encode()).hexdigest() + ".mp4"
            dest = media/name
            prior = old_media.get(episode_id)
            if prior and prior[0] == 'media/'+name and dest.is_file() and sha256_file(dest)==prior[1]:
                added.append((episode_id, *prior))
                continue
            temp = media/(name+'.partial.mp4')
            try:
                encode(episode, temp, n, ff)
                temp.replace(dest)
            finally:
                temp.unlink(missing_ok=True)
            added.append((episode_id, 'media/'+name, sha256_file(dest)))
        if missing:
            raise ValueError(f"Missing RLDS source records: {list(missing)}")
        conn.execute("CREATE TEMP TABLE added_media(episode_id VARCHAR, path VARCHAR, digest VARCHAR)")
        if added:
            conn.executemany("INSERT INTO added_media VALUES (?,?,?)", added)
        joints = ','.join(f'coalesce(o.q{i},j.q{i})/10000.0' for i in range(1,8))
        caps = {s:(v,"Frozen RLDS channel inventory.") for s,v in
                conn.execute("SELECT signal,available FROM source_libero.dataset_capabilities").fetchall()}
        caps["contact_force"] = (False, "No force signal in this RLDS archive; all retained samples are NULL.")
        self.added_media = added
        self.robot = report.get("robot")
        fingerprint = sha256(json.dumps([report['inventory_sha256'],sorted(added)],separators=(',',':')).encode()).hexdigest()
        priorities = "CASE suite " + " ".join(f"WHEN {sql_text(s)} THEN {i}" for i,s in enumerate(SUITE_PRIORITY)) + " ELSE 99 END"
        return NormalizedDataset(
            "SELECT *, 'scenes/'||suite||'/'||task_id||'.json' AS scene_path FROM source_libero.tasks",
            """SELECT e.episode_id,e.source_key,e.suite,e.task_id,e.task_prompt,e.num_frames,
                 e.has_video OR a.path IS NOT NULL AS has_video,coalesce(e.video_path,a.path) AS video_path,
                 e.time_base_note FROM source_libero.episodes e LEFT JOIN added_media a USING (episode_id)""",
            f"""SELECT f.* EXCLUDE(gripper_open), f.gripper_open, NULL::DOUBLE AS gripper_state,
                 NULL::DOUBLE AS contact_force,NULL::DOUBLE[3] AS force_xyz,NULL::DOUBLE[3] AS torque_xyz,
                 [{joints}]::DOUBLE[7] AS joint_angles
                 FROM source_libero.frames f JOIN source_libero.episodes e USING(episode_id)
                 JOIN source_libero.frame_joints j ON e.eid=j.eid AND f.step=j.step
                 LEFT JOIN source_libero.frame_joint_overflow o ON o.eid=j.eid AND o.step=j.step""",
            f"SELECT *, {priorities} AS priority,NULL::DOUBLE AS force_threshold FROM source_libero.presets",
            caps, fingerprint, CALIBRATION)
