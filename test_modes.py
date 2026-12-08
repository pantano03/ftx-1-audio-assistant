import unittest
from mode_commands import mode_command

class ModeTests(unittest.TestCase):
    def test_exact_mode_aliases_and_acronym_punctuation(self):
        for phrase,code in [('set mode to u.s.b.','2'),('set mode upper side band','2'),
                            ('change mode to l s b','1'),('set mode c.w.','3'),
                            ('set mode to f.m.','4'),('set mode to a.m.','5'),
                            ('select mode data u.s.b.','C'),('set mode data lsb','8'),
                            ('set mode c four f m','H'),('set mode narrow fm','B')]:
            with self.subTest(phrase=phrase):self.assertEqual(mode_command(phrase),('set mode',code))
    def test_no_guessing_alternatives_negation_or_repeated_commands(self):
        for phrase in ['set mode not usb','set mode usb or lsb','set mode usb and confirm',
                       'set mode upper sideband. set mode upper sideband.',
                       'set mode sideband','set mode ssb','set mode us be']:
            with self.subTest(phrase=phrase),self.assertRaises(ValueError):mode_command(phrase)

if __name__=='__main__':unittest.main()
