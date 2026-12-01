import unittest
from pathlib import Path

from Declare4Py.D4PyEventLog import D4PyEventLog
from Declare4Py.ProcessMiningTasks.Discovery.BranchedDeclareMiner import BranchedDeclareMiner
from Declare4Py.ProcessModels.DeclareModel import DeclareModelTemplate
from Declare4Py.ProcessModels.BranchedDeclareModel import BranchingSide

LOG_PATH = Path(__file__).resolve().parents[3] / "test_logs" / "branched_example.xes"

# Traces of the log (index: case name, activities):
# 0: case 1, Submit, Approve, Complete
# 1: case 2: Submit, Review, Approve, Transact
# 2: case 3: Submit, Review, Reject


class TestBranchedDeclareMiner(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.log = D4PyEventLog(case_name="case:concept:name")
        cls.log.parse_xes_log(str(LOG_PATH))


    def test_trace_sets_singular(self):
        #checks that the groups for singular binary constraints are created correctly
        miner = BranchedDeclareMiner(self.log, consider_vacuity=False, min_support=0.5,
                                    templates=[DeclareModelTemplate.RESPONSE], max_branches=2,
                                    verbose=False)
        groups = miner.compute_trace_sets()
        expected = {"Approve": {0, 1},"Complete": {0}, "Reject": {2}, "Review": {1, 2}, "Transact": {1}}
        self.assertEqual(groups[("RESPONSE", "Submit")], expected)

    def test_or_branching(self):
        # Transact covers only trace 1, which Approve covers too: its contribution is 0, so it should be removed
        targets = {
            "Approve": {0, 1},
            "Transact": {1},
            "Reject": {2}
        }
        branches, traces = BranchedDeclareMiner.find_or_branches_bounded(targets, max_branches=2)

        self.assertEqual(branches, {"Approve", "Reject"})
        self.assertEqual(traces, {0, 1, 2})

    def test_or_support(self):
        #checks that the or constraint satisfies at least the same amount of traces as its singular targets/sources
        miner = BranchedDeclareMiner(self.log, consider_vacuity=False, min_support=0.5,
                                    templates=[DeclareModelTemplate.RESPONSE], max_branches=2,
                                    verbose=False)
        groups = miner.compute_trace_sets()
        model = miner.run()

        for constraint in model.constraints:
            source, targets = constraint["activities"]
            for t in targets:
                single_traces = groups[(constraint["template"].name, source)][t]

                self.assertGreaterEqual(len(constraint["traces"]), len(single_traces))

    def test_serialization(self):
        #checks constraints generated correctly
        model = BranchedDeclareMiner(self.log, consider_vacuity=False, min_support=0.5,
                                    templates=[DeclareModelTemplate.RESPONSE], max_branches=2,
                                    verbose=False).run()
        expected = "Response[Submit, OR{Complete, Review}] | | |"
        self.assertIn(expected, model.serialized_constraints)



    def test_source_branched_or(self):
        #checks that it works also for source branched constraints
        miner = BranchedDeclareMiner(self.log, consider_vacuity=False, min_support=0.5,
                                    templates=[DeclareModelTemplate.RESPONSE], max_branches=2,
                                    verbose=False)
        groups = miner.compute_trace_sets(BranchingSide.SOURCE)
        expected = {"Submit": {0, 1}, "Review": {1}}
        self.assertEqual(groups[("RESPONSE", "Approve")], expected)
        model = miner.run(side=BranchingSide.SOURCE)
        expected_constraint = "Response[OR{Review, Submit}, Approve] | | |"
        self.assertIn(expected_constraint, model.serialized_constraints)



if __name__ == "__main__":
    unittest.main()