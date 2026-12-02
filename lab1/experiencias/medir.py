#!/usr/bin/env python3
"""Lab 1 - Parte B2: mede RTT e debito TCP na topologia DoisSites
para varias combinacoes de bw/delay/loss na ligacao s1-s2.

Uso (a partir da pasta lab1/):
    sudo python3 experiencias/medir.py            # 3 repeticoes
    sudo python3 experiencias/medir.py --rep 1    # mais rapido

Resultados em experiencias/resultados.csv (sem abrir o CLI).
"""
import argparse
import csv
import os
import re
import sys
import time

from mininet.net import Mininet
from mininet.link import TCLink
from mininet.log import setLogLevel
from mininet.clean import cleanup

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, '..', 'topologias'))
from dois_sites import DoisSites  # noqa: E402

# (bw Mbit/s, delay, loss %)
PLANO = [
    (10, '20ms', 0),    # base
    (10, '20ms', 1),    # perda
    (10, '20ms', 5),
    (10, '5ms', 0),     # atraso
    (10, '50ms', 0),
    (1, '20ms', 0),     # largura de banda
    (100, '20ms', 0),
    (10, '5ms', 1),     # atraso x perda
    (10, '50ms', 1),
]

UNIDADES = {'bits/sec': 1e-6, 'Kbits/sec': 1e-3, 'Mbits/sec': 1, 'Gbits/sec': 1e3}


def para_mbps(texto):
    """'9.56 Mbits/sec' -> 9.56"""
    valor, unidade = texto.split()
    return float(valor) * UNIDADES[unidade]


def medir_rtt(origem, destino, n=10):
    """Devolve (rtt_medio_ms, rtt_mdev_ms, perda_pct) de ping -c n."""
    saida = origem.cmd(f'ping -c {n} -q {destino.IP()}')
    perda = re.search(r'([\d.]+)% packet loss', saida)
    rtt = re.search(r'= [\d.]+/([\d.]+)/[\d.]+/([\d.]+) ms', saida)
    perda = float(perda.group(1)) if perda else 100.0
    if rtt:
        return float(rtt.group(1)), float(rtt.group(2)), perda
    return None, None, perda


def uma_experiencia(bw, delay, loss, segundos):
    topo = DoisSites(n=1, bw=bw, delay=delay, loss=loss)
    net = Mininet(topo=topo, link=TCLink, autoSetMacs=True)
    try:
        net.start()
        a1, b1 = net.get('a1', 'b1')
        net.pingAll()  # aquece: instala regras e preenche ARP
        rtt, mdev, perda = medir_rtt(a1, b1)
        servidor, _cliente = net.iperf((a1, b1), l4Type='TCP', seconds=segundos)
        return rtt, mdev, perda, para_mbps(servidor)
    finally:
        net.stop()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--rep', type=int, default=3, help='repeticoes por combinacao')
    p.add_argument('--seg', type=int, default=10, help='duracao do iperf (s)')
    p.add_argument('--out', default=os.path.join(AQUI, 'resultados.csv'))
    args = p.parse_args()

    setLogLevel('warning')
    cleanup()

    campos = ['bw_mbps', 'delay', 'loss_pct', 'repeticao',
              'rtt_medio_ms', 'rtt_mdev_ms', 'ping_perda_pct', 'debito_mbps']
    with open(args.out, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(campos)
        total = len(PLANO) * args.rep
        k = 0
        for bw, delay, loss in PLANO:
            for r in range(1, args.rep + 1):
                k += 1
                print(f'[{k}/{total}] bw={bw} delay={delay} loss={loss}% rep={r}',
                      flush=True)
                t0 = time.time()
                rtt, mdev, perda, debito = uma_experiencia(bw, delay, loss, args.seg)
                w.writerow([bw, delay, loss, r, rtt, mdev, perda, round(debito, 3)])
                f.flush()
                print(f'    rtt={rtt} ms  debito={debito:.2f} Mbit/s  '
                      f'({time.time() - t0:.0f}s)', flush=True)

    print(f'\nResultados gravados em {args.out}')


if __name__ == '__main__':
    main()
