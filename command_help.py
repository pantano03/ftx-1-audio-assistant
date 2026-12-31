"""Spoken command catalogue, available without a connected or identified radio."""
import re


class UnrecognizedCommand(ValueError):
    """Speech does not name a supported command; offer the full spoken guide."""


def is_help(text):
    text = ' '.join(re.sub(r'[.!?;,]', '', text.lower()).split())
    return text in {'help', 'help me', 'list commands', 'list all commands',
                    'available commands', 'what can i say', 'what commands can i use'}


# Each command has a parser example so tests can check the guide against the
# real command dispatcher. Confirmation is a physical wheel action, not speech.
COMMANDS = (
    ('help', 'help', 'Help lists the commands.'),
    ('status', 'status', 'Status reads frequency, mode and power together.'),
    ('read frequency', 'read frequency', 'Read frequency.'),
    ('read mode', 'read mode', 'Read mode.'),
    ('read power', 'read power', 'Read power. You can also just say frequency, mode or power.'),
    ('set frequency', 'set frequency to fourteen point two five zero',
     'Set frequency to fourteen point two five zero. You can also say the frequency alone. '
     'Megahertz is assumed; kilohertz and hertz are also accepted. Use individual digits after point.'),
    ('set mode', 'set mode to upper sideband', 'Set mode to upper sideband, or another supported mode.'),
    ('set power', 'set power to five watts', 'Set power to five watts, or another allowed whole number of watts.'),
    ('start field tuning', 'start field tuning', 'Start field tuning, or start tuning, prepares low power C W tuning.'),
    ('finish tuning', 'finish tuning', 'Finish tuning, or finish field tuning, restores frequency, mode and power.'),
    ('read swr', 'read swr', 'Read S W R, or check S W R. This requires you to key manually with an antenna or dummy load connected.'),
    ('signal report', 'signal report', 'Signal report reads the strength of the station being received, such as five nine.'),
    ('zero in', 'zero in',
     'Zero in corrects tuning by ear. On sideband and A M it moves to the nearest whole kilohertz. '
     'On C W the radio tunes to the signal being received.'),
    ('assistant_update', 'update assistant', 'Update, or update assistant, checks for assistant updates.'),
    ('shutdown', 'shutdown', 'Shutdown, or power off, shuts down the assistant.'),
    ('confirmations', 'disable confirmations',
     'Disable confirmations makes radio changes without asking. Enable confirmations asks again.'),
    ('repeat', 'repeat', 'Repeat reads a pending proposal again.'),
    ('cancel', 'cancel', 'Cancel cancels a pending proposal.'),
)

# These are the modes selectable by the voice parser. Other CAT readback modes
# are deliberately not advertised as selectable voice commands.
MODE_CHOICES = (
    ('upper sideband', '2'), ('lower sideband', '1'),
    ('C W upper', '3'), ('C W lower', '7'), ('F M', '4'), ('A M', '5'),
    ('data upper sideband', 'C'), ('data lower sideband', '8'),
    ('narrow F M', 'B'), ('narrow A M', 'D'), ('data F M', 'A'),
    ('narrow data F M', 'F'), ('C four F M digital narrow', 'H'),
    ('C four F M voice wide', 'I'),
)


def spoken_help(unrecognized=False):
    """Small speech chunks start promptly and reuse the normal audio/mute path."""
    intro = 'Command not recognized. Here are the commands.' if unrecognized else 'Here are the commands.'
    texts = [item[2] for item in COMMANDS]
    return (
        intro + ' Click the wheel to cancel this help. ' + ' '.join(texts[:5]),
        ' '.join(texts[5:8]),
        'Mode choices are: ' + '. '.join(', '.join(name for name, _ in MODE_CHOICES[start:start+3])
                                       for start in range(0, len(MODE_CHOICES), 3)) + '. '
        'Available modes and setting limits depend on the radio.',
        ' '.join(texts[8:11]),
        ' '.join(texts[11:]),
        'Unless confirmations are disabled, briefly click the wheel to confirm a proposed change. Updates and shutdown always need a click. Saying confirm does not approve a change. '
        'Say cancel or remain silent to cancel. Turn the wheel for speaker volume. '
        'If asked to identify a radio, say its manufacturer and model, then click to confirm.',
    )
