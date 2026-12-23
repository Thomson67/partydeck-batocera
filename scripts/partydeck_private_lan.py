"""Session-owned LAN. All links live in private network namespaces.

No named namespaces, host interfaces, host firewall rules or host routes are created.
Namespace FDs pin ownership; the setns helper refuses the host namespace.
"""
import ctypes,errno,os,select,shutil,socket,subprocess,sys
from partydeck_i18n import tr


def enter(fd,host,command):
    stat=os.fstat(fd)
    if (stat.st_dev,stat.st_ino)==host:
        raise RuntimeError(tr('LAN privé : espace réseau hôte refusé.'))
    if not command:raise ValueError(tr('LAN privé : commande cible absente.'))
    libc=ctypes.CDLL(None,use_errno=True)
    libc.setns.argtypes=[ctypes.c_int,ctypes.c_int]
    libc.setns.restype=ctypes.c_int
    if libc.setns(fd,0x40000000)!=0:
        err=ctypes.get_errno();raise OSError(err,os.strerror(err))
    os.close(fd)
    os.execvp(command[0],command)


def enter_path(path,expected,host,command):
    # Gamescope can close inherited FDs when spawning its child. Open the
    # supervisor-owned namespace here and validate its identity before setns.
    fd=os.open(path,os.O_RDONLY|os.O_CLOEXEC)
    stat=os.fstat(fd)
    if (stat.st_dev,stat.st_ino)!=expected:
        os.close(fd)
        raise RuntimeError(tr('LAN privé : espace réseau terminé.'))
    enter(fd,host,command)


class PrivateLAN:
    def __init__(self,count,*,shared=False,subnet_broadcast=False,link=None):
        minimum = 1 if shared and not link else 2
        if type(count) is not int or not minimum <= count <= (8 if link else 4):
            if link:
                raise ValueError(tr('Réglages LAN invalides.'))
            raise ValueError(tr('LAN privé : choisissez de 2 à 4 joueurs.'))
        self.count=1 if shared else count
        self.shared=shared
        self.subnet_broadcast=subnet_broadcast
        self.link = link
        self.indices = link.slots if link else range(self.count)
        if link and (shared or link.total != count or not 1 <= len(self.indices) <= 4
                     or not 1 <= count - len(self.indices) <= 4 or self.indices.step != 1
                     or self.indices.start not in (0, count - len(self.indices))):
            raise ValueError(tr('Réglages LAN invalides.'))
        # Global player indices, only local slots have a namespace.
        self.holders = [None] * self.indices.start
        self.fds = [None] * self.indices.start
        self.host=os.stat('/proc/self/ns/net')

    def address(self,index):return '127.0.0.1' if self.shared else f'192.168.247.{11+index}'

    def prefix(self,index):
        if index not in self.indices:raise ValueError(tr('Réglages LAN invalides.'))
        fd=self.fds[index];stat=os.fstat(fd)
        if (stat.st_dev,stat.st_ino)==(self.host.st_dev,self.host.st_ino):
            raise RuntimeError(tr('LAN privé : espace réseau hôte refusé.'))
        if self.holders[index].poll() is not None:
            raise RuntimeError(tr('LAN privé : espace réseau terminé.'))
        return [sys.executable,__file__,'_enter',str(fd),
                str(self.host.st_dev),str(self.host.st_ino),'--']

    def child_prefix(self,index):
        self.prefix(index)  # Recheck ownership and holder lifetime.
        stat=os.fstat(self.fds[index])
        return [sys.executable,__file__,'_enter-path',
                f'/proc/{self.holders[index].pid}/ns/net',
                str(stat.st_dev),str(stat.st_ino),
                str(self.host.st_dev),str(self.host.st_ino),'--']

    def command(self,index,args,**kwargs):
        return subprocess.run(self.prefix(index)+args,pass_fds=(self.fds[index],),
                              stdin=subprocess.DEVNULL,check=True,timeout=5,**kwargs)

    def start(self):
        for tool in ('ip',):
            if not shutil.which(tool):raise RuntimeError(tr('LAN privé : commande absente ({p0}).',p0=tool))
        try:
            for index in self.indices:
                process=subprocess.Popen([sys.executable,__file__,'_hold'],stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True,close_fds=True)
                self.holders.append(process)
                if not select.select([process.stdout],[],[],5)[0]:
                    raise RuntimeError(tr('LAN privé : création de l’espace réseau trop longue.'))
                line=process.stdout.readline().decode(errors='replace').strip()
                if line!='READY':raise RuntimeError(tr('LAN privé indisponible : {p0}',p0=line))
                process.stdout.close()
                self.fds.append(os.open(f'/proc/{process.pid}/ns/net',os.O_RDONLY|os.O_CLOEXEC))
                self.command(index,['ip','link','set','lo','up'])
            if self.shared:
                return self
            # Some LAN discovery clients use the broadcast advertised by each interface.
            first = self.indices.start
            broadcast = ['brd', '+'] if self.subnet_broadcast else []
            self.command(first,['ip','link','add','br0','type','bridge'])
            self.command(first,['ip','addr','add',self.address(first)+'/24',*broadcast,'dev','br0'])
            self.command(first,['ip','link','set','br0','up'])
            for index in self.indices[1:]:
                port,peer=f'p{index}',f'e{index}'
                # Both veth ends are born in the first local game namespace.
                self.command(first,['ip','link','add',port,'type','veth','peer','name',peer])
                self.command(first,['ip','link','set',peer,'netns',str(self.holders[index].pid)])
                self.command(first,['ip','link','set',port,'master','br0'])
                self.command(first,['ip','link','set',port,'up'])
                self.command(index,['ip','link','set',peer,'name','eth0'])
                self.command(index,['ip','addr','add',self.address(index)+'/24',*broadcast,'dev','eth0'])
                self.command(index,['ip','link','set','eth0','up'])
            for index in self.indices:
                interface='br0' if index==first else 'eth0'
                if self.link:
                    self.command(index, ['ip', 'link', 'set', interface, 'mtu', '1360'])
                self.command(index,['ip','route','add','255.255.255.255/32','dev',interface])
                # No default route: Linux returns ENETUNREACH, which UMU
                # recognises as offline. An explicit unreachable route returns
                # EHOSTUNREACH instead and aborts UMU 1.4.4 before Proton.
                print(tr('LAN privé J{p0} : {p1} ; Internet désactivé pour cette instance.',p0=index+1,p1=self.address(index)),flush=True)
            if self.link:
                self.attach(first)
            return self
        except BaseException:
            self.close();raise

    def attach(self, first):
        self.probe = self.open_probe(first, tap=True)

    def open_probe(self, index, *, tap=False):
        # Create interfaces and sockets only after entering the pinned namespace.
        local, remote = socket.socketpair()
        with local, remote:
            command = self.prefix(index) + [sys.executable, __file__, '_tap' if tap else '_probe', str(remote.fileno())]
            try:
                subprocess.run(command, pass_fds=(self.fds[index], remote.fileno()),
                               stdin=subprocess.DEVNULL, check=True, timeout=10)
                local.settimeout(2)
                _, fds, _, _ = socket.recv_fds(local, 1, 2)
                if len(fds) != (2 if tap else 1):
                    for fd in fds:
                        os.close(fd)
                    raise OSError('TAP')
            except (OSError, subprocess.SubprocessError) as error:
                raise RuntimeError(tr('Impossible de créer le pont LAN. Vérifiez /dev/net/tun et le module tun.')) from error
        try:
            for fd in fds:
                os.set_inheritable(fd, False)
            probe = socket.socket(fileno=fds[-1])
        except OSError:
            for fd in fds:
                os.close(fd)
            raise
        if tap:
            self.link.tap = fds[0]
        return probe

    def verify_link(self, pump, *, all_players=False):
        from contextlib import ExitStack
        # The launcher checks the two bridges. The standalone diagnostic can
        # also exercise every veth and every local and remote pair of seats.
        with ExitStack() as stack:
            first = self.indices.start
            # The host verifies the same bridge again on every guest return.
            # close() owns the primary probe for the lifetime of that bridge.
            probes = {first: self.probe}
            if not self.link.host or all_players:
                stack.enter_context(self.probe)
            if all_players:
                for index in self.indices[1:]:
                    probes[index] = stack.enter_context(self.open_probe(index))
            other = len(self.indices) if self.link.host else 0
            seats = range(self.count) if all_players else (first, other)
            self.check_routes(probes, seats, pump)

    def check_routes(self, probes, seats, pump, port=39755, *, link=None):
        import time
        if link is None:
            link = self.link
        link.publish(bridge=True)
        link.wait('bridge', pump)
        data = bytes.fromhex(link.token)
        targets = {probe: {(self.address(peer), port) for peer in seats if peer != index}
                   for index, probe in probes.items()}
        missing = {probe: destinations.copy() for probe, destinations in targets.items()}
        for probe in targets:
            probe.setblocking(False)
        deadline = time.monotonic() + 15
        next_send = 0
        while time.monotonic() < deadline:
            pump()
            link.check()
            if time.monotonic() >= next_send:
                for probe, destinations in targets.items():
                    for destination in destinations:
                        probe.sendto(data, destination)
                next_send = time.monotonic() + .2
            for probe in select.select(list(targets), [], [], .05)[0]:
                packet, source = probe.recvfrom(128)
                if packet == data:
                    missing[probe].discard(source)
            if not any(missing.values()):
                link.publish(verified=True)
                if link.remote.get('verified') is True:
                    print(tr('LAN vérifié entre les deux PC. Mêmes ports UDP disponibles.'), flush=True)
                    return
        for index, probe in probes.items():
            if missing[probe]:
                print(f'PartyDeck LAN J{index+1} · RX ? {sorted(missing[probe])}', flush=True)
        raise RuntimeError(tr('Les PC sont associés mais le trafic du jeu ne passe pas entre les deux réseaux privés.'))

    def close(self):
        if hasattr(self, "probe"):self.probe.close()
        for fd in self.fds:
            if fd is not None:os.close(fd)
        self.fds=[]
        for process in reversed(self.holders):
            if process is None:continue
            try:
                if process.stdin:process.stdin.close()
                if process.poll() is None:
                    process.terminate()
                    try:process.wait(timeout=2)
                    except subprocess.TimeoutExpired:process.kill();process.wait()
                else:process.wait()
                if process.stdout:process.stdout.close()
            except OSError:pass
        self.holders=[]


def open_tap(channel):
    import fcntl, struct
    verify_offline()
    fd = os.open('/dev/net/tun', os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
    # Linux TUNSETIFF, IFF_TAP | IFF_NO_PI. No persistent device.
    fcntl.ioctl(fd, 0x400454ca, struct.pack('16sH22x', b'pdlan', 0x1002))
    subprocess.run(['ip', 'link', 'set', 'pdlan', 'mtu', '1360', 'master', 'br0', 'up'], check=True)
    try:
        send_probe(channel, [fd])
    finally:
        os.close(fd)


def send_probe(channel, extra=()):
    with socket.socket(fileno=channel) as pipe, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(('', 39755))
        socket.send_fds(pipe, [b'1'], [*extra, probe.fileno()])


def verify_offline():
    # Same route-only UDP connect used by UMU; no packet payload is sent.
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as probe:
            probe.settimeout(3)
            probe.connect(('1.1.1.1',53))
    except OSError as error:
        if error.errno==errno.ENETUNREACH:return
        raise RuntimeError(tr('LAN privé : erreur réseau {p0}, ENETUNREACH attendu pour UMU.',p0=error.errno)) from error
    raise RuntimeError(tr('LAN privé : une route Internet est disponible de façon inattendue.'))


def verify(count):
    lan=PrivateLAN(count);server=None
    try:
        lan.start()
        for index in range(count):
            lan.command(index,[sys.executable,__file__,'_verify-offline'])
        # Prove that two namespaces can own UDP 3658 concurrently and exchange
        # data, before loading any ROM, Wine prefix, graphics or mod.
        code=("import socket\ns=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)\n"
              "s.settimeout(10)\ns.bind(('0.0.0.0',3658))\nprint('READY',flush=True)\n"
              f"for _ in range({count-1}):\n data,peer=s.recvfrom(128)\n s.sendto(data,peer)\n")
        server=subprocess.Popen(lan.prefix(0)+[sys.executable,'-u','-c',code],
            pass_fds=(lan.fds[0],),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        if not select.select([server.stdout],[],[],5)[0] or server.stdout.readline()!=b'READY\n':
            raise RuntimeError(tr('LAN privé : serveur de test UDP indisponible.'))
        for index in range(1,count):
            client=("import socket\ns=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)\n"
                    "s.settimeout(3)\ns.bind(('0.0.0.0',3658))\n"
                    f"s.sendto(b'partydeck-udp',({lan.address(0)!r},3658))\n"
                    "assert s.recvfrom(128)[0]==b'partydeck-udp'\n")
            lan.command(index,[sys.executable,'-c',client])
        server.wait(timeout=3)
        if server.returncode:raise RuntimeError(tr('LAN privé : échec du test UDP.'))
        print(tr('LAN privé OK : port UDP 3658 distinct et échanges entre joueurs vérifiés.'),flush=True)
    finally:
        if server is not None:
            if server.poll() is None:server.terminate();server.wait(timeout=3)
            if server.stdout:server.stdout.close()
        lan.close()


if __name__=='__main__':
    try:
        if sys.argv[1:] == ['_hold']:
            libc=ctypes.CDLL(None,use_errno=True)
            if libc.unshare(0x40000000)!=0:
                err=ctypes.get_errno();raise OSError(err,os.strerror(err))
            print('READY',flush=True)
            sys.stdin.buffer.read()
        elif len(sys.argv)>=7 and sys.argv[1]=='_enter' and sys.argv[5]=='--':
            enter(int(sys.argv[2]),(int(sys.argv[3]),int(sys.argv[4])),sys.argv[6:])
        elif len(sys.argv)>=9 and sys.argv[1]=='_enter-path' and sys.argv[7]=='--':
            enter_path(sys.argv[2],(int(sys.argv[3]),int(sys.argv[4])),
                       (int(sys.argv[5]),int(sys.argv[6])),sys.argv[8:])
        elif len(sys.argv)==3 and sys.argv[1]=='_tap':open_tap(int(sys.argv[2]))
        elif len(sys.argv)==3 and sys.argv[1]=='_probe':send_probe(int(sys.argv[2]))
        elif sys.argv[1:]==['_verify-offline']:verify_offline()
        elif sys.argv[1:2]==['verifier']:verify(int(sys.argv[2]) if len(sys.argv)>2 else 2)
        else:raise ValueError('Usage: partydeck_private_lan.py verifier [2|3|4]')
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        print(tr('LAN privé : {p0}',p0=str(error)),file=sys.stderr);raise SystemExit(1)
