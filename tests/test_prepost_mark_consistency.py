from pathlib import Path
import ast
import subprocess
import unittest
S=Path(__file__).resolve().parents[1]/'arvexq/ui/static/app.js'
class PrePostMarkConsistency(unittest.TestCase):
 def test_live_preoff_marks_and_immutable_postoff_original(self):
  # Execute the existing behavior regression against the real display function.
  # Morning originals stay immutable; they must not overwrite newer pre-off
  # inputs, and are the authority once the race has started. The former text
  # assertion required the retired morning-before-post override instead.
  root=S.parents[3]
  result=subprocess.run(['node','scripts/arvexq_production_boundaries_smoke.cjs'],
                        cwd=root,capture_output=True,text=True,timeout=30)
  self.assertEqual(result.returncode,0,result.stdout+result.stderr)
 def test_both_circuits_use_observed_evidence_consensus(self):
  # Display side: since the 2026-11-28 rebuild the app only shows the
  # racecard and the marks the publisher put in the pack. It builds no
  # prediction of its own, so it must carry no per-circuit scoring and
  # no retired display-side prediction builder.
  s=S.read_text(encoding='utf-8')
  self.assertNotIn('function narScoreRows(',s)
  self.assertNotIn('function assignObservedPredictionMarks(',s)
  self.assertNotIn('ARVEXQProductionPrediction',s)
  self.assertNotIn('function arvexqFactorValues',s)
  self.assertNotIn('arvexq-true-run-pure-sectional-v2',s)
  # Production side: the marks in every pack are built by the publisher,
  # and since the old forecast routes were deleted (2026-11-30) both
  # circuits (中央・地方) are issued by the materials-only lanes inside
  # the single build function build_publish_detail — the NAR lane for
  # segment nar, the JRA lane for segment jra_flat. The retired
  # clean-forecast foundation is not imported or called anywhere in
  # the build, and neither are the v9b post-processing or the
  # override guard.
  root=S.parents[3]
  pub=(root/'scripts/arvexq_rewrite_publish.py').read_text(encoding='utf-8')
  self.assertNotIn('from rewrite.analysis.clean_forecast import',pub)
  self.assertNotIn('apply_nk_foundation',pub)
  self.assertNotIn('apply_override_guard',pub)
  self.assertNotIn('postprocess_forecast',pub)
  self.assertIn('arvexq.prediction.oddsfree_nar',pub)
  self.assertIn('arvexq.prediction.oddsfree_jra',pub)
  tree=ast.parse(pub)
  builds=[n for n in tree.body
          if isinstance(n,ast.FunctionDef) and n.name=='build_publish_detail']
  self.assertEqual(len(builds),1)
  imports=[n for n in ast.walk(builds[0])
           if isinstance(n,ast.ImportFrom)
           and (n.module or '').startswith('arvexq.prediction.oddsfree')]
  self.assertEqual(sorted(n.module for n in imports),
                   ['arvexq.prediction.oddsfree_jra',
                    'arvexq.prediction.oddsfree_nar'])
if __name__=='__main__':unittest.main()
