# Lab 3 - Parte B: switch de aprendizagem escrito de raiz
from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import CONFIG_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from ryu.ofproto import ofproto_v1_3
from ryu.lib.packet import packet, ethernet, ether_types


class LearningSwitch(app_manager.RyuApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.mac_to_port = {}  # {dpid: {mac: porta}}

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):
        dp = ev.msg.datapath
        ofp, parser = dp.ofproto, dp.ofproto_parser
        # TODO 1: table-miss - prioridade 0, match vazio, envia o pacote
        # inteiro ao controlador (OFPCML_NO_BUFFER: o switch nao guarda buffer)
        match = parser.OFPMatch()
        actions = [parser.OFPActionOutput(ofp.OFPP_CONTROLLER,
                                          ofp.OFPCML_NO_BUFFER)]
        self.add_flow(dp, 0, match, actions)
        self.logger.info('s%s ligou-se: table-miss instalada', dp.id)

    def add_flow(self, dp, priority, match, actions, idle=0, table_id=0):
        ofp, parser = dp.ofproto, dp.ofproto_parser
        inst = [parser.OFPInstructionActions(ofp.OFPIT_APPLY_ACTIONS, actions)]
        # TODO 2: construir o FLOW_MOD e envia-lo ao switch
        mod = parser.OFPFlowMod(datapath=dp, table_id=table_id,
                                priority=priority, match=match,
                                instructions=inst, idle_timeout=idle)
        dp.send_msg(mod)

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

        # TODO 3: aprender eth.src -> in_port para este switch
        self.mac_to_port.setdefault(dp.id, {})
        self.mac_to_port[dp.id][src] = in_port

        # TODO 4: porta de saida conhecida, ou FLOOD se o destino e desconhecido
        if dst in self.mac_to_port[dp.id]:
            out_port = self.mac_to_port[dp.id][dst]
        else:
            out_port = ofp.OFPP_FLOOD

        self.logger.info('PACKET_IN s%s porta %s: %s -> %s, saida %s',
                         dp.id, in_port, src, dst,
                         'FLOOD' if out_port == ofp.OFPP_FLOOD else out_port)

        actions = [parser.OFPActionOutput(out_port)]

        # TODO 5: se o destino e conhecido, instalar regra (expira 30 s sem trafego)
        if out_port != ofp.OFPP_FLOOD:
            match = parser.OFPMatch(in_port=in_port, eth_src=src, eth_dst=dst)
            self.add_flow(dp, 1, match, actions, idle=30)
            self.logger.info('  FLOW_MOD s%s: in_port=%s %s -> %s => output:%s',
                             dp.id, in_port, src, dst, out_port)

        # TODO 6: devolver o pacote ao switch (PACKET_OUT)
        # data so e preciso quando o switch nao guardou o pacote em buffer
        data = msg.data if msg.buffer_id == ofp.OFP_NO_BUFFER else None
        out = parser.OFPPacketOut(datapath=dp, buffer_id=msg.buffer_id,
                                  in_port=in_port, actions=actions, data=data)
        dp.send_msg(out)
