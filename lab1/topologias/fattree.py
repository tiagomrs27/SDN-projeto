#!/usr/bin/env python3
# Lab 1 - Desafio nivel 2: data center em miniatura (fat-tree com k=4)
#
# k=4 -> 4 pods, cada um com 2 switches de agregacao e 2 de edge
#   core:        (k/2)^2 = 4 switches
#   agregacao:   k*k/2   = 8 switches
#   edge:        k*k/2   = 8 switches
#   hosts:       k^3/4   = 16 hosts (2 por cada edge)
#   total:       20 switches, 16 hosts
#
# Links core-agregacao a 10 Mbit/s, restantes (agregacao-edge e edge-host) a 100 Mbit/s.
#
# Uso:
#   sudo python3 fattree.py
#   sudo mn --custom fattree.py --topo fattree,4 --link tc --controller none
#
# Atencao: a fat-tree tem ciclos, por isso sem STP ou um controlador que
# trate dos ciclos o pingall gera uma tempestade de broadcast. Aqui so se
# valida a estrutura (nodes / net).

from mininet.topo import Topo
from mininet.net import Mininet
from mininet.link import TCLink
from mininet.cli import CLI
from mininet.log import setLogLevel, info


class FatTree(Topo):
    def build(self, k=4, bw_core=10, bw_resto=100):
        assert k % 2 == 0, 'k tem de ser par'
        metade = k // 2
        dpid = [0]

        def switch(nome):
            # dpid explicito para nao haver colisoes entre c1, a1, e1...
            dpid[0] += 1
            return self.addSwitch(nome, dpid='%016x' % dpid[0])

        # switches core: c1..c4
        core = [switch(f'c{i + 1}') for i in range(metade * metade)]

        h = 0
        for pod in range(k):
            agg = [switch(f'a{pod * metade + i + 1}') for i in range(metade)]
            edge = [switch(f'e{pod * metade + i + 1}') for i in range(metade)]

            # agregacao i do pod liga aos core i*metade .. i*metade+metade-1
            for i, a in enumerate(agg):
                for j in range(metade):
                    self.addLink(a, core[i * metade + j], bw=bw_core)

            # cada edge liga a todas as agregacoes do pod
            for e in edge:
                for a in agg:
                    self.addLink(e, a, bw=bw_resto)

                # metade hosts por edge
                for _ in range(metade):
                    h += 1
                    self.addLink(self.addHost(f'h{h}'), e, bw=bw_resto)


topos = {'fattree': FatTree}


if __name__ == '__main__':
    setLogLevel('info')
    topo = FatTree(k=4)
    net = Mininet(topo=topo, link=TCLink, controller=None)
    net.start()

    core = [s for s in net.switches if s.name.startswith('c')]
    agg = [s for s in net.switches if s.name.startswith('a')]
    edge = [s for s in net.switches if s.name.startswith('e')]
    info(f'\n*** Validacao: {len(net.switches)} switches '
         f'({len(core)} core, {len(agg)} agregacao, {len(edge)} edge), '
         f'{len(net.hosts)} hosts, {len(net.links)} links\n\n')

    CLI(net)
    net.stop()
