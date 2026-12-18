"""Private-only topology planning, pinned namespace ownership and rollback.

Kernel namespace creation cannot be exercised in the CI container. The shipped
verifier performs the actual same-port UDP exchange on the Batocera host.
"""
import io,os,sys,subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import partydeck_private_lan as n

for bad in (1,0,5,True,'2'):
    try:n.PrivateLAN(bad);raise AssertionError(bad)
    except ValueError:pass
lan=n.PrivateLAN(2)
fd=os.open('/proc/self/ns/net',os.O_RDONLY)
lan.fds=[fd];lan.holders=[Mock(**{'poll.return_value':None})]
try:
    try:lan.prefix(0);raise AssertionError('host netns accepted')
    except RuntimeError:pass
finally:os.close(fd)

# The entry helper rejects the host FD itself, even if invoked directly.
fd=os.open('/proc/self/ns/net',os.O_RDONLY)
try:
    result=subprocess.run([sys.executable,n.__file__,'_enter',str(fd),str(lan.host.st_dev),str(lan.host.st_ino),'--','/bin/true'],
                          pass_fds=(fd,),capture_output=True,text=True)
    assert result.returncode==1 and ('host network' in result.stderr or 'réseau hôte' in result.stderr)
finally:os.close(fd)

# The syscall helper enters the pinned FD, closes it, and execs argv literally.
with patch.object(n.os,'fstat',return_value=SimpleNamespace(st_dev=1,st_ino=2)),\
     patch.object(n.ctypes,'CDLL') as library,patch.object(n.os,'close') as close,\
     patch.object(n.os,'execvp') as execute:
    library.return_value.setns.return_value=0
    n.enter(44,(1,3),['/bin/echo','literal $(not a shell)'])
    library.return_value.setns.assert_called_once_with(44,0x40000000)
    close.assert_called_once_with(44)
    execute.assert_called_once_with('/bin/echo',['/bin/echo','literal $(not a shell)'])
with patch.object(n.os,'fstat',return_value=SimpleNamespace(st_dev=1,st_ino=2)),\
     patch.object(n.ctypes,'CDLL') as library,patch.object(n.ctypes,'get_errno',return_value=1),\
     patch.object(n.os,'execvp') as execute:
    library.return_value.setns.return_value=-1
    try:n.enter(44,(1,3),['/bin/true']);raise AssertionError('failed setns accepted')
    except OSError:pass
    execute.assert_not_called()

# Opening by path never trusts a recycled holder PID or a host namespace.
with patch.object(n.os,'open',return_value=44), \
     patch.object(n.os,'fstat',return_value=SimpleNamespace(st_dev=1,st_ino=2)), \
     patch.object(n.os,'close') as close,patch.object(n,'enter') as enter:
    n.enter_path('/proc/123/ns/net',(1,2),(1,3),['/bin/true'])
    enter.assert_called_once_with(44,(1,3),['/bin/true'])
    close.assert_not_called()
    enter.reset_mock()
    try:n.enter_path('/proc/123/ns/net',(1,4),(1,3),['/bin/true']);raise AssertionError('recycled PID accepted')
    except RuntimeError:pass
    close.assert_called_once_with(44)
    enter.assert_not_called()
fd=os.open('/proc/self/ns/net',os.O_RDONLY)
try:
    stat=os.fstat(fd)
    result=subprocess.run([sys.executable,n.__file__,'_enter-path',f'/proc/{os.getpid()}/ns/net',
                          str(stat.st_dev),str(stat.st_ino),str(stat.st_dev),str(stat.st_ino),'--','/bin/true'],
                          capture_output=True,text=True)
    assert result.returncode==1 and ('host network' in result.stderr or 'réseau hôte' in result.stderr)
finally:os.close(fd)

def holder(pid):
    p=Mock(pid=pid,stdin=Mock(),stdout=io.BytesIO(b'READY\n'))
    p.poll.return_value=None
    return p

for count,broadcast in ((2,False),(3,False),(4,False),(2,True),(3,True),(4,True)):
    lan=n.PrivateLAN(count,subnet_broadcast=broadcast);holders=[holder(100+i) for i in range(count)]
    with patch.object(n.shutil,'which',return_value='/bin/tool'),\
         patch.object(n.subprocess,'Popen',side_effect=holders),\
         patch.object(n.select,'select',side_effect=lambda *a:([a[0][0]],[],[])),\
         patch.object(n.os,'open',side_effect=range(200,200+count)),\
         patch.object(n.os,'fstat',side_effect=lambda fd:SimpleNamespace(st_dev=lan.host.st_dev,st_ino=lan.host.st_ino+fd)),\
         patch.object(n.os,'close') as close,\
         patch.object(n.subprocess,'run',return_value=Mock(returncode=0)) as run:
        lan.start()
        assert [lan.address(i) for i in range(count)]==[f'192.168.247.{11+i}' for i in range(count)]
        commands=[call.args[0] for call in run.call_args_list]
        # Every mutation is prefixed with a pinned, private network FD.
        assert all(cmd[:3]==[sys.executable,n.__file__,'_enter'] and cmd[6]=='--' for cmd in commands)
        assert sum('veth' in cmd for cmd in commands)==count-1
        assert sum('brd' in cmd and '+' in cmd for cmd in commands)==(count if broadcast else 0)
        assert not any('default' in cmd for cmd in commands)  # ENETUNREACH, not EHOSTUNREACH.
        assert all(call.kwargs['pass_fds'] for call in run.call_args_list)
        for i in range(1,count):
            assert [sys.executable,n.__file__,'_enter','200',str(lan.host.st_dev),str(lan.host.st_ino),'--',
                    'ip','link','set',f'e{i}','netns',str(100+i)] in commands
        prefix=lan.child_prefix(count-1)
        assert prefix[2]=='_enter-path' and prefix[3]==f'/proc/{100+count-1}/ns/net'
        assert prefix[-1]=='--' and prefix[4:6]==[str(lan.host.st_dev),str(lan.host.st_ino+200+count-1)]
        lan.close()
        assert close.call_count==count and lan.fds==[]
        assert all(p.terminate.called for p in holders)
        lan.close()  # Cleanup is idempotent.

lan=n.PrivateLAN(2);holders=[holder(100),holder(101)]
with patch.object(n.shutil,'which',return_value='/bin/tool'),\
     patch.object(n.subprocess,'Popen',side_effect=holders),\
     patch.object(n.select,'select',side_effect=lambda *a:([a[0][0]],[],[])),\
     patch.object(n.os,'open',side_effect=[200,201]),\
     patch.object(n.os,'fstat',side_effect=lambda fd:SimpleNamespace(st_dev=lan.host.st_dev,st_ino=lan.host.st_ino+fd)),\
     patch.object(n.os,'close') as close,\
     patch.object(n.subprocess,'run',side_effect=[Mock(returncode=0),subprocess.CalledProcessError(1,'ip')]):
    try:lan.start();raise AssertionError('failure swallowed')
    except subprocess.CalledProcessError:pass
    assert close.call_count==2 and all(p.terminate.called for p in holders)
    assert not lan.fds and not lan.holders
print('LAN privé : topologies 2–4 joueurs, refus de l’espace hôte, descripteurs épinglés et nettoyage après échec vérifiés.')

# UMU 1.4.4 handles ENETUNREACH as offline, but re-raises EHOSTUNREACH.
# The verifier must detect this regression without ever sending UDP payloads.
with patch.object(n.socket,'socket') as factory:
    probe=factory.return_value.__enter__.return_value
    probe.connect.side_effect=OSError(n.errno.ENETUNREACH,'Network unreachable')
    n.verify_offline()
    probe.connect.assert_called_once_with(('1.1.1.1',53))
    for error in (OSError(n.errno.EHOSTUNREACH,'No route to host'),None):
        probe.connect.side_effect=error
        try:n.verify_offline();raise AssertionError('incorrect offline state accepted')
        except RuntimeError:pass
    probe.send.assert_not_called();probe.sendto.assert_not_called()
print('UMU : sonde hors ligne ENETUNREACH, refus de EHOSTUNREACH et absence de route Internet vérifiés.')

# Linked sessions only provision local seats. The guest's first interface
# must be br0, even when the first local game is J3 or J4.
for offset, count, total in ((0,1,2), (1,1,2), (0,2,4), (2,2,4), (1,3,4), (3,1,4), (0,4,8), (4,4,8), (4,1,5)):
    link = SimpleNamespace(slots=range(offset, offset+count), total=total)
    lan = n.PrivateLAN(total, link=link, subnet_broadcast=True)
    holders = [holder(100+i) for i in link.slots]
    with patch.object(n.shutil, 'which', return_value='/bin/ip'), \
         patch.object(n.subprocess, 'Popen', side_effect=holders), \
         patch.object(n.select, 'select', side_effect=lambda *a: ([a[0][0]],[],[])), \
         patch.object(n.os, 'open', side_effect=range(200, 200+count)), \
         patch.object(n.os, 'close') as close, patch.object(lan, 'command') as run, \
         patch.object(lan, 'attach') as attach:
        lan.start()
        attach.assert_called_once_with(offset)
        commands = [call.args for call in run.call_args_list]
        assert all(i in link.slots for i, cmd in commands)
        assert sum('veth' in cmd for i, cmd in commands) == count-1
        for i in link.slots:
            interface = 'br0' if i == offset else 'eth0'
            assert (i,['ip','addr','add',f'192.168.247.{11+i}/24','brd','+','dev',interface]) in commands
            assert (i,['ip','link','set',interface,'mtu','1360']) in commands
            assert lan.holders[i].pid == 100+i
        lan.close()
        assert close.call_count == count and all(p.terminate.called for p in holders)

# Keep the real Unix-domain descriptor handoff. Substitute only the kernel
# network namespace and TAP setup with an ordinary local socket pair.
link = SimpleNamespace(slots=range(1,2), total=2)
lan = n.PrivateLAN(2, link=link)
lan.fds.append(os.open('/dev/null', os.O_RDONLY))
tap, other = n.socket.socketpair()
with tap, other, n.socket.socket(n.socket.AF_INET,n.socket.SOCK_DGRAM) as probe:
    def send_pair(command, **kwargs):
        channel = int(command[-1])
        assert command[-2] == '_tap' and kwargs['pass_fds'] == (lan.fds[1], channel)
        with n.socket.socket(fileno=os.dup(channel)) as pipe:
            n.socket.send_fds(pipe, [b'1'], [tap.fileno(), probe.fileno()])
    with patch.object(lan, 'prefix', return_value=['private']), patch.object(n.subprocess, 'run', side_effect=send_pair):
        lan.attach(1)
    assert not os.get_inheritable(link.tap) and not lan.probe.get_inheritable()
    os.write(link.tap, b'frame')
    assert other.recv(5) == b'frame'
    assert lan.probe.type == n.socket.SOCK_DGRAM
    lan.close()
    os.close(link.tap)
print('Two-PC LAN: local bridge, global addresses, MTU and descriptor handoff verified.')
