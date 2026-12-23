"""Checks of the keys' part of LoRa's settings (lorakeys.js) and of the
LoRa keys message as stream.js decodes it, run in Node.js, skipped where
it is missing. The changes that it sends are the engine's to take."""

import json
import shutil
import subprocess
import unittest

from radiolack.plugins.lorakeys import LoraKeys
from radiolack.server import WEB_DIR

NODE = shutil.which("node")
SCRIPT = """
const k = await import(process.argv[1]);
const s = await import(process.argv[2]);
const message = JSON.parse(process.argv[3]);
console.log(JSON.stringify({
  kinds: ['meshtastic', 'later'].map(k.kindName),
  changes: [[' Boats ', ' AQ==\\n', null], ['Boats', 'Ag==', 1], ['', 'AQ==', null], ['Boats', ' ', null]]
    .map((typed) => k.keyChange(...typed)),
  decoded: [message, { ...message, keys: [...message.keys, { id: 'x', name: 'A', kind: 'b' }, null, { id: 3 }] },
    { ...message, keys: 3 }, { ...message, limit: null }].map(s.decodeLoraKeys),
}));
"""


@unittest.skipIf(NODE is None, "Node.js is missing")
class KeysPartTest(unittest.TestCase):
    def test_what_it_sends_and_reads(self):
        keys = LoraKeys()
        keys.apply({"add": {"kind": "meshtastic", "name": "Boats", "key": "AQ=="}})
        message = {"type": "lora_keys", "keys": keys.describe(), "limit": 50}
        done = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, (WEB_DIR / "lorakeys.js").as_uri(),
                               (WEB_DIR / "stream.js").as_uri(), json.dumps(message)],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout)
        self.assertEqual(result["kinds"], ["Meshtastic channel", "Key"])
        added, replaced, *refused = result["changes"]
        engine = LoraKeys()
        for change in (added, replaced):
            engine.apply(change["change"])
        self.assertEqual(engine.describe(), keys.describe())
        self.assertEqual([each["error"] for each in refused],
                         ["Type the channel's name, as in its application.", "Type its key."])
        expected = {"keys": keys.describe(), "limit": 50}
        self.assertEqual(result["decoded"], [expected, expected, None, None])


if __name__ == "__main__":
    unittest.main()
