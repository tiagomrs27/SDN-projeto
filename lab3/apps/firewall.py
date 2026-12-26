# Lab 3 - Partes C e D: firewall proativa (politica em JSON, tabela 0)
# + switch de aprendizagem reativo (tabela 1) + eventos de porta e de regras
import json

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import CONFIG_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from ryu.ofproto import ofproto_v1_3
from ryu.lib.packet import packet, ethernet, ether_types

POLICY = 'politicas/firewall.json'
PROTO = {'icmp': 1, 'tcp': 6, 'udp': 17}


class Firewall(app_manager.RyuApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.mac_to_port = {}  # {dpid: {mac: porta}}

    # ------------------------------------------------------------------
    # Ligacao do switch: ACL proativa (tabela 0) + table-miss (tabela 1)
    # ------------------------------------------------------------------
    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):
        dp = ev.msg.datapath
        ofp, parser = dp.ofproto, dp.ofproto_parser
        self.install_acl(dp)
        # table-miss da tabela 1: o que nao foi aprendido vai ao controlador
        actions = [parser.OFPActionOutput(ofp.OFPP_CONTROLLER,
                                          ofp.OFPCML_NO_BUFFER)]
        self.add_flow(dp, 0, parser.OFPMatch(), actions, table_id=1)
        self.logger.info('s%s ligou-se: ACL na tabela 0, table-miss na tabela 1',
                         dp.id)

    def install_acl(self, dp):
        ofp, parser = dp.ofproto, dp.ofproto_parser
        with open(POLICY) as f:
            policy = json.load(f)
        for r in policy:
            fields = {'eth_type': 0x0800, 'ip_proto': PROTO[r['proto']],
                      'ipv4_src': r['src'], 'ipv4_dst': r['dst']}
            if r['proto'] == 'tcp' and 'dst_port' in r:
                fields['tcp_dst'] = r['dst_port']
            if r['proto'] == 'udp' and 'dst_port' in r:
                fields['udp_dst'] = r['dst_port']
            match = parser.OFPMatch(**fields)
            inst = []  # sem instrucoes = drop
            dp.send_msg(parser.OFPFlowMod(datapath=dp, table_id=0, priority=100,
                                          match=match, instructions=inst))
            self.logger.info('  ACL s%s: %s', dp.id, r)
        # regra por omissao da tabela 0: seguir para a tabela 1
        goto = [parser.OFPInstructionGotoTable(1)]
        dp.send_msg(parser.OFPFlowMod(datapath=dp, table_id=0, priority=0,
                                      match=parser.OFPMatch(),
                                      instructions=goto))

    def add_flow(self, dp, priority, match, actions, idle=0, table_id=0,
                 flags=0):
        ofp, parser = dp.ofproto, dp.ofproto_parser
        inst = [parser.OFPInstructionActions(ofp.OFPIT_APPLY_ACTIONS, actions)]
        mod = parser.OFPFlowMod(datapath=dp, table_id=table_id,
                                priority=priority, match=match,
                                instructions=inst, idle_timeout=idle,
                                flags=flags)
        dp.send_msg(mod)

    # ------------------------------------------------------------------
    # Encaminhamento reativo (tabela 1)
    # ------------------------------------------------------------------
    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def packet_in_handler(self, ev):
        msg = ev.msg
        dp = msg.datapath
        ofp, parser = dp.ofproto, dp.ofproto_parser
        in_port = msg.match['in_port']

        eth = packet.Packet(msg.data).get_protocols(ethernet.ethernet)[0]
        if eth.ethertype == ether_types.ETH_TYPE_LLDP:
            return
        src, dst = eth.src, eth.dst

        self.mac_to_port.setdefault(dp.id, {})
        self.mac_to_port[dp.id][src] = in_port

        if dst in self.mac_to_port[dp.id]:
            out_port = self.mac_to_port[dp.id][dst]
        else:
            out_port = ofp.OFPP_FLOOD

        self.logger.info('PACKET_IN s%s porta %s: %s -> %s, saida %s',
                         dp.id, in_port, src, dst,
                         'FLOOD' if out_port == ofp.OFPP_FLOOD else out_port)

        actions = [parser.OFPActionOutput(out_port)]
        if out_port != ofp.OFPP_FLOOD:
            match = parser.OFPMatch(in_port=in_port, eth_src=src, eth_dst=dst)
            # OFPFF_SEND_FLOW_REM: o switch avisa quando a regra expira
            self.add_flow(dp, 1, match, actions, idle=30, table_id=1,
                          flags=ofp.OFPFF_SEND_FLOW_REM)
            self.logger.info('  FLOW_MOD s%s tabela 1: in_port=%s %s -> %s => output:%s',
                             dp.id, in_port, src, dst, out_port)

        data = msg.data if msg.buffer_id == ofp.OFP_NO_BUFFER else None
        out = parser.OFPPacketOut(datapath=dp, buffer_id=msg.buffer_id,
                                  in_port=in_port, actions=actions, data=data)
        dp.send_msg(out)

    # ------------------------------------------------------------------
    # Parte D.1 - mudancas de porta (PORT_STATUS)
    # ------------------------------------------------------------------
    @set_ev_cls(ofp_event.EventOFPPortStatus, MAIN_DISPATCHER)
    def port_status_handler(self, ev):
        msg = ev.msg
        dp, ofp = msg.datapath, msg.datapath.ofproto
        parser = dp.ofproto_parser
        port = msg.desc.port_no
        motivo = {ofp.OFPPR_ADD: 'ADD', ofp.OFPPR_DELETE: 'DELETE',
                  ofp.OFPPR_MODIFY: 'MODIFY'}.get(msg.reason, '?')
        em_baixo = bool(msg.desc.state & ofp.OFPPS_LINK_DOWN)
        self.logger.info('s%s porta %s %s (%s)', dp.id, port, motivo,
                         'link em baixo' if em_baixo else 'link em cima')

        if msg.reason == ofp.OFPPR_DELETE or em_baixo:
            # esquecer os MACs aprendidos nessa porta
            tabela = self.mac_to_port.get(dp.id, {})
            esquecidos = [mac for mac, p in tabela.items() if p == port]
            for mac in esquecidos:
                del tabela[mac]
            # apagar as regras da tabela 1 que saem por essa porta...
            dp.send_msg(parser.OFPFlowMod(datapath=dp, table_id=1,
                                          command=ofp.OFPFC_DELETE,
                                          out_port=port, out_group=ofp.OFPG_ANY,
                                          match=parser.OFPMatch()))
            # ...e as que fazem match em pacotes que entram por ela
            dp.send_msg(parser.OFPFlowMod(datapath=dp, table_id=1,
                                          command=ofp.OFPFC_DELETE,
                                          out_port=ofp.OFPP_ANY,
                                          out_group=ofp.OFPG_ANY,
                                          match=parser.OFPMatch(in_port=port)))
            # (a table-miss sai para CONTROLLER e tem match vazio, por isso fica)
            self.logger.info('  s%s: esquecidos %d MACs da porta %s e apagadas '
                             'as regras da tabela 1 que a usam',
                             dp.id, len(esquecidos), port)

    # ------------------------------------------------------------------
    # Parte D.2 - regras que expiram (FLOW_REMOVED)
    # ------------------------------------------------------------------
    @set_ev_cls(ofp_event.EventOFPFlowRemoved, MAIN_DISPATCHER)
    def flow_removed_handler(self, ev):
        m = ev.msg
        ofp = m.datapath.ofproto
        motivo = {ofp.OFPRR_IDLE_TIMEOUT: 'idle_timeout',
                  ofp.OFPRR_HARD_TIMEOUT: 'hard_timeout',
                  ofp.OFPRR_DELETE: 'apagada'}.get(m.reason, m.reason)
        self.logger.info('regra removida (%s) s%s: %s pacotes=%d bytes=%d duracao=%ds',
                         motivo, m.datapath.id, m.match, m.packet_count,
                         m.byte_count, m.duration_sec)
