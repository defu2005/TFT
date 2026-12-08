import json
import py_compile
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_yolo_colab_bundle import prepare_yolo_colab_bundle


class PrepareYoloColabBundleTests(unittest.TestCase):
    def make_dataset(self, root, segments=3, records_per_segment=2, label='0 0.5 0.5 0.2 0.2\n'):
        rows = []
        for seg in range(segments):
            for idx in range(records_per_segment):
                stem = f's{seg}_f{idx}'
                folder = root / f'match_chunks_{seg}' / f'chunk_{idx:02d}'
                folder.mkdir(parents=True, exist_ok=True)
                image = folder / f'{stem}.jpg'
                image.write_bytes(b'fake-image')
                labels = root / 'labels'
                labels.mkdir(exist_ok=True)
                (labels / f'{stem}.txt').write_text(label, encoding='utf-8')
                rows.append({'stem': stem, 'image_path': str(image.relative_to(root)),
                             'label_path': str(Path('labels') / f'{stem}.txt'), 'boxes': 1})
        manifest = root / 'export_manifest.json'
        manifest.write_text(json.dumps({'schema': 'tft.yolo.board_dataset.v1', 'records': rows}), encoding='utf-8')
        return manifest

    def test_grouped_bundle_and_generated_script(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = self.make_dataset(root)
            out = root / 'bundle'
            result = prepare_yolo_colab_bundle(manifest, out, val_ratio=0.34, seed=7)
            self.assertTrue(result['leakage_check_passed'])
            self.assertEqual(result['train_frames'] + result['val_frames'], 6)
            self.assertEqual(result['val_frames'], 2)
            data = (out / 'data.yaml').read_text(encoding='utf-8')
            self.assertIn('path: .', data)
            self.assertIn('train: images/train', data)
            self.assertIn('val: images/val', data)
            self.assertEqual(len(list((out / 'images').rglob('*.jpg'))), 6)
            self.assertEqual(len(list((out / 'labels').rglob('*.txt'))), 6)
            for image in (out / 'images').rglob('*.jpg'):
                self.assertTrue((out / 'labels' / image.relative_to(out / 'images').with_suffix('.txt')).exists())
            py_compile.compile(str(out / 'train_yolov8_board.py'), doraise=True)

    def test_single_segment_has_no_validation_and_warns(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = self.make_dataset(root, segments=1)
            result = prepare_yolo_colab_bundle(manifest, root / 'bundle')
            self.assertEqual(result['val_frames'], 0)
            self.assertTrue(result['warnings'])
            self.assertTrue(result['leakage_check_passed'])

    def test_rejects_sealed_and_parent_traversal_paths(self):
        for image_path in ('holdout-sealed/a.jpg', '../outside.jpg'):
            with self.subTest(image_path=image_path), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                manifest = root / 'in.json'
                manifest.write_text(json.dumps({'schema': 'tft.yolo.board_dataset.v1', 'records': [
                    {'image_path': image_path, 'label_path': 'x.txt'}]}), encoding='utf-8')
                with self.assertRaises(ValueError):
                    prepare_yolo_colab_bundle(manifest, root / 'out')

    def test_rejects_invalid_label_class_and_bbox(self):
        for label in ('3 0.5 0.5 0.2 0.2\n', '0 0.5 0.5 1.2 0.2\n'):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                manifest = self.make_dataset(root, segments=1, records_per_segment=1, label=label)
                with self.assertRaises(ValueError):
                    prepare_yolo_colab_bundle(manifest, root / 'bundle')

    def test_rejects_val_ratio_outside_range(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = self.make_dataset(root, segments=1)
            for ratio in (-0.1, 0.5001, float('nan'), float('inf')):
                with self.subTest(ratio=ratio), self.assertRaises(ValueError):
                    prepare_yolo_colab_bundle(manifest, root / 'bundle', val_ratio=ratio)


if __name__ == '__main__':
    unittest.main()
