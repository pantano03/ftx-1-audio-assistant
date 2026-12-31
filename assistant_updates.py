"""Voice application's thin client for its independent, signed-release worker."""
import json
from pathlib import Path
import subprocess
import sys

HOME = Path('/usr/local/lib/ftx-assistant-updater')
STATE = Path.home()/'.local/state/ftx-assistant-updates'


def installed_version(root):
    try: return json.loads((Path(root)/'version.json').read_text())['version']
    except (OSError, ValueError, KeyError): return '0.0.0'


def action(text):
    text = ' '.join(text.lower().strip().rstrip('.!?').split())
    return text in {'update','update assistant','update the assistant','check for assistant updates',
                    'check assistant updates','check for updates','update assistance'}


def check():
    if not (HOME/'worker.py').exists(): raise ValueError('Assistant updates need one time setup.')
    try:
        result = subprocess.run([sys.executable, str(HOME/'worker.py'), 'check'],
                                capture_output=True, text=True, timeout=90)
        answer=json.loads(result.stdout)
        if result.returncode:
            messages={'runtime':'This update needs administrator setup before it can be installed.',
                      'verification':'The update could not be verified. The current version is unchanged.',
                      'network':'Could not check for updates. Please check the internet connection and try again.'}
            raise ValueError(messages.get(answer.get('code'),messages['verification']))
        return answer
    except ValueError as error:
        if not isinstance(error,json.JSONDecodeError):raise
        raise ValueError('The update service returned an invalid response.') from error
    except (subprocess.SubprocessError, OSError) as error:
        print('Assistant update check failed:', repr(error), flush=True)
        raise ValueError('Could not check for updates. Please check the internet connection and try again.') from error


def install(identity):
    subprocess.run([sys.executable, str(HOME/'worker.py'), 'queue', '--id', identity],
                   capture_output=True, text=True, check=True, timeout=15)
    # The worker keeps one result per release, so a repeated failure looks
    # already announced. Forget that before retrying the same release.
    try:
        if json.loads((STATE/'result.json').read_text())['id'] == identity:
            (STATE/'announced-id').unlink(missing_ok=True)
    except (OSError, ValueError, KeyError): pass
    subprocess.run(['/usr/bin/systemctl','--user','start','--no-block','ftx-assistant-updater.service'],
                   capture_output=True, text=True, check=True, timeout=10)


def notice():
    try:
        value = json.loads((STATE/'result.json').read_text())
        marker = STATE/'announced-id'
        identity = str(value['id'])+':'+str(value['outcome'])
        if marker.exists() and marker.read_text() == identity: return None
        message = {'installed':'Assistant updated.',
                   'rolled_back':'Update failed. The previous version has been restored.',
                   'failed':'The update could not be installed. The previous version is still running.'}[value['outcome']]
        temporary = marker.with_suffix('.new');temporary.write_text(identity);temporary.replace(marker)
        return message
    except (OSError, ValueError, KeyError): return None
