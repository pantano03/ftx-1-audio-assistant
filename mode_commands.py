"""Exact mode aliases. Never choose a mode by fuzzy spelling or confidence."""
import re
from command_help import UnrecognizedCommand

ALIASES={
    'usb':'2','uppersideband':'2',
    'lsb':'1','lowersideband':'1',
    'cw':'3','cwupper':'3','cwusb':'3',
    'cwlower':'7','cwlsb':'7','cwreverse':'7',
    'fm':'4','frequencymodulation':'4',
    'am':'5','amplitudemodulation':'5',
    'datausb':'C','datau':'C','datauppersideband':'C','digitaluppersideband':'C',
    'datalsb':'8','datal':'8','datalowersideband':'8','digitallowersideband':'8',
    'narrowfm':'B','fmnarrow':'B','fmn':'B',
    'narrowam':'D','amnarrow':'D','amn':'D',
    'datafm':'A','narrowdatafm':'F',
    'c4fm':'H','cfourfm':'H','c4fmdn':'H','c4fmdigitalnarrow':'H',
    'cfourfmdigitalnarrow':'H',
    'c4fmvw':'I','c4fmvoicewide':'I','cfourfmvoicewide':'I',
}

def mode_command(text):
    match=re.fullmatch(r'(?:set|change|select|switch)(?: the)? mode(?: to)? (.+)',text)
    if not match:return None
    # Punctuation and spaces within an acronym or "side band" do not change
    # its meaning. Extra words (negation/alternatives/another command) still fail.
    compact=re.sub(r'[^a-z0-9]','',match[1])
    if compact in ('ssb','sideband'):
        raise ValueError('Please specify upper sideband or lower sideband.')
    if compact not in ALIASES:
        raise UnrecognizedCommand('Mode not recognized.')
    return 'set mode',ALIASES[compact]
