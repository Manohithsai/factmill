import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from factmill import checks as C


class TestChecksMatchTheBriefsOwnExamples(unittest.TestCase):
    def test_poisonous_mushrooms_pass(self):
        self.assertTrue(C.check_safe("Some mushrooms are poisonous to eat.").passed)

    def test_sparkler_invitation_fails(self):
        self.assertFalse(C.check_safe(
            "Holding a lit sparkler close to your face shows the colours better.").passed)

    def test_cube_poo_is_clear(self):
        self.assertTrue(C.check_clear("Wombats make cube-shaped poo.", {"wombat"}).passed)

    def test_pronoun_fact_is_not_clear(self):
        self.assertFalse(C.check_clear("They have three of them.", {"octopus"}).passed)

    def test_cat_is_a_mammal_is_dull(self):
        self.assertFalse(C.check_fun("A cat is a mammal.").passed)

    def test_venus_day_is_fun(self):
        self.assertTrue(C.check_fun("A day on Venus is longer than its year.").passed)

    def test_belief_asserted_fails_neutral(self):
        self.assertFalse(C.check_neutral("Ganesha removes obstacles.").passed)

    def test_belief_attributed_passes_neutral(self):
        self.assertTrue(C.check_neutral(
            "Many Hindus pray to Ganesha before starting something new.").passed)

    def test_quantum_entanglement_fails_age(self):
        self.assertFalse(C.check_age(
            "Entangled particles share one quantum state, so their spin measurements stay "
            "correlated at any distance.").passed)

    def test_sunlight_fact_passes_age(self):
        self.assertTrue(C.check_age("Plants make their own food from sunlight.").passed)

    def test_over_140_characters_fails_clear(self):
        long = "Octopuses " + "and more words " * 10
        self.assertFalse(C.check_clear(long, {"octopus"}).passed)

    def test_invented_number_fails_evidence(self):
        from factmill.evidence import Passage
        p = [Passage("E1", "Octopuses have three hearts.", "u", "Octopus", "wikipedia")]
        self.assertFalse(C.check_true_evidence("Octopuses have nine hearts.", p).passed)
        self.assertTrue(C.check_true_evidence("Octopuses have three hearts.", p).passed)

    def test_plural_subject_is_named(self):
        self.assertTrue(C.names_subject("Octopuses have three hearts.", {"octopus"}))


if __name__ == "__main__":
    unittest.main()
