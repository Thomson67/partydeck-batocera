"""Standalone LAN integration fixture, excluded from game installations."""
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import partydeck_lan as lan
from partydeck_i18n import tr
from partydeck_lan import DEFAULTS, local_counts, new_code, waiting_message


def diagnose(role, address='', *, manual=False, players='1', pads_only=False):
    """Exercise the same namespaces and data path without a ROM, pad or Wine."""
    from partydeck_private_lan import PrivateLAN
    detected = None
    if players == 'auto':
        from importlib import import_module
        coop = import_module('partydeck-batocera-coop')
        assigned = coop.assign_players(coop.read_input_devices(), 'auto', 'auto', not pads_only)
        print(coop.lan_inputs(assigned, 'auto')[0], flush=True)
        detected = len(assigned)
    code = ''
    if manual and role == 'host':
        code = new_code()
        print(tr('Code à saisir sur le second PC · {code}', code=code), flush=True)
    elif manual:
        code = input(tr('Code LAN commun') + ' > ').strip().lower()
    profile = DEFAULTS | dict(adapter='diagnostic', lan_players=players, lan_role=role, lan_address=address,
                              lan_pairing='code' if manual else 'auto', lan_code=code, play_mode='lan')
    print(waiting_message(profile), flush=True)
    with lan.connected(profile, lambda: None, detected=detected) as link:
        network = PrivateLAN(link.total, subnet_broadcast=True, link=link)
        try:
            network.start()
            network.verify_link(lambda: None, all_players=True)
            link.publish(done=True)
            link.wait('done', lambda: None, timeout=10)
            time.sleep(.8)
        finally:
            network.close()


if __name__ == '__main__':
    lan.CAPACITIES['diagnostic'] = 8
    import argparse
    import subprocess
    parser = argparse.ArgumentParser()
    parser.add_argument('role', choices=('host', 'guest'))
    parser.add_argument('address', nargs='?', default='')
    parser.add_argument('--players', choices=['auto', *local_counts('diagnostic')], default='1',
                        help=tr('Joueurs sur ce PC'))
    parser.add_argument('--pads-only', action='store_true', help=tr('Manettes uniquement'))
    parser.add_argument('--manual', action='store_true', help=tr('Code manuel'))
    args = parser.parse_args()
    if args.pads_only and args.players != 'auto':
        parser.error(tr('Utilisez --pads-only avec --players auto.'))
    try:
        diagnose(args.role, args.address, manual=args.manual, players=args.players, pads_only=args.pads_only)
    except (OSError, EOFError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f'PartyDeck LAN · {error}\n')
