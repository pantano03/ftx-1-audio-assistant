"""Choose Whisper encoder context without cutting off longer recordings."""
PROMPT=('Amateur radio control. Commands: help, list commands, status, read frequency, read mode, read power, '
        'set frequency, set mode, set power, start field tuning, finish tuning, update assistant, '
        'update, check for assistant updates, shutdown, disable confirmations, enable confirmations, cancel, repeat, read SWR, signal report, zero in. '
        'Modes: upper sideband USB, lower sideband LSB, CW, FM, AM, '
        'data upper sideband DATA USB, data lower sideband DATA LSB, '
        'narrow FM, narrow AM, C4FM.')

def encoder_context(frame_count,sample_rate,prefer_accuracy=True):
    if sample_rate<=0 or frame_count<0:raise ValueError('Invalid recording dimensions')
    # Owner observed repeated commands after the short-window experiment.
    # Production uses full context until real-voice accuracy is established.
    if prefer_accuracy:return 1500
    # 512 encoder positions cover 10.24 seconds. Limit eligibility to 8 seconds
    # including recorded silence, leaving headroom. Longer clips retain the
    # original full 30-second context and Whisper's usual chunk processing.
    return 512 if frame_count<=8*sample_rate else 1500
