import unittest
import pandas as pd
from backend.app.services.analysis import profile, transform

class ProfilingTests(unittest.TestCase):
    def test_numeric_and_missing_statistics(self):
        df = pd.DataFrame({"amount": ["1", "2", "3", None], "code": ["01", "02", None, "02"]})

        amount, code = profile(df)["cols"]
        self.assertEqual((amount["missing_pct"], amount["median"], amount["q1"], amount["q3"]), (25.0, 2.0, 1.5, 2.5))
        self.assertEqual((code["num"], code["missing_pct"]), (False, 25.0))
        self.assertTrue(pd.isna(df.loc[3, "amount"]))
        self.assertEqual(transform(df, ["median"]).loc[3, "amount"], "2.0")
