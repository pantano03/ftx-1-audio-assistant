"""Help must prepare speech during playback and never hang on cancellation."""
from threading import Event
import unittest
from unittest.mock import patch

from command_help import spoken_help
from speech_stream import confirmation_question, prefetched_sentences
import app


class SpeechStreamTests(unittest.TestCase):
    def test_next_sentence_is_prepared_before_consumer_requests_it(self):
        second_ready = Event()
        def source():
            yield 'first'
            second_ready.set()
            yield 'second'
        with prefetched_sentences(source(), Event()) as sentences:
            self.assertEqual(next(sentences), 'first')
            self.assertTrue(second_ready.wait(1))
            self.assertEqual(next(sentences), 'second')
            self.assertEqual(list(sentences), [])

    def test_cancel_with_full_queue_stops_producer(self):
        produced = []
        filled = Event()
        cancelled = Event()
        def source():
            for number in range(100):
                produced.append(number)
                if len(produced) == 3:
                    filled.set()
                yield number
        with prefetched_sentences(source(), cancelled) as sentences:
            self.assertTrue(filled.wait(1))
            cancelled.set()
            self.assertEqual(list(sentences), [])
        self.assertLessEqual(len(produced), 3)

    def test_generation_error_is_reported_instead_of_silent_wait(self):
        def source():
            yield 'first'
            raise RuntimeError('Voice failed')
        with prefetched_sentences(source(), Event()) as sentences:
            self.assertEqual(next(sentences), 'first')
            with self.assertRaisesRegex(RuntimeError, 'Voice failed'):
                next(sentences)

    def test_help_sentences_are_short_enough_to_avoid_long_mode_render(self):
        for section in spoken_help():
            for sentence in section.split('. '):
                self.assertLessEqual(len(sentence.split()), 28, sentence)

    def test_confirmation_uses_separate_native_question_sentence(self):
        for proposal in ('Set power to six watts?', 'Use radio Yaesu FTX one.',
                         'Shut down the assistant', 'Update found. Install now'):
            self.assertTrue(confirmation_question(proposal).endswith('. Is that correct?'))
            self.assertNotIn('?.', confirmation_question(proposal))

    def test_setting_update_shutdown_and_tuning_prompts_are_questions(self):
        baseline = dict(frequency=14074000, mode='upper sideband', power=6)
        plan = dict(target=baseline)
        with (patch.dict(app.STATE, pending=None),
              patch.object(app, 'speak'),
              patch.object(app, 'snapshot', return_value=baseline),
              patch.object(app, 'setting_frame'),
              patch.object(app, 'TUNING', active=False) as tuning,
              patch.object(app.system_power, 'available', return_value=True),
              patch.object(app.UPDATES, 'check', return_value=dict(status='available', id='a'*64, version='1.0.2'))):
            tuning.plan_start.return_value = plan
            for command in ('set frequency 14.074', 'set mode usb', 'set power six watts',
                            'update assistant', 'shutdown', 'start field tuning'):
                app.command(command)
                self.assertTrue(app.STATE['pending']['prompt'].endswith('. Is that correct?'), command)


if __name__ == '__main__':
    unittest.main()
