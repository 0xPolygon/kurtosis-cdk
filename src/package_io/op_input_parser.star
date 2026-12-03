constants = import_module("./constants.star")
op_sanity_check = import_module("./op_sanity_check.star")


def _sort_dict_by_values(d):
    sorted_items = sorted(d.items(), key=lambda x: x[0])
    return {k: v for k, v in sorted_items}


def _default_participant(
    log_format=constants.LOG_FORMAT.json,
    op_node_image=constants.DEFAULT_IMAGES.get("op_node_image"),
):
    return _sort_dict_by_values(
        {
            "el": {
                "type": "op-reth",
                "image": constants.DEFAULT_IMAGES.get("op_reth_image"),
                "extra_params": (
                    ["--log.stdout.format=json"]
                    if log_format == constants.LOG_FORMAT.json
                    else []
                ),
            },
            "cl": {
                "type": "op-node",
                "image": op_node_image,
                "extra_params": [
                    "--rollup.l1-chain-config=/l1/genesis.json",  # required by op-node:v1.14 and greater
                    # This devnet runs a fast L1 (default 2s slots), but op-node's L1 head HTTP poll
                    # defaults to 12s (6x the block time). Each poll then sees a multi-block head jump,
                    # which op-node misreads as a possible reorg and reacts by stalling L1/L2 finality
                    # for minutes at a time instead of advancing it on its normal epoch cadence. That
                    # starves the op-succinct proposer (it only proves *finalized* L2 blocks) and times
                    # out FEP L2->L1 bridge claims ("the deposit seems to be stuck"). Polling the head
                    # every 1s lets op-node track the fast L1 cleanly so finality advances steadily.
                    "--l1.http-poll-interval=1s",
                ]
                + (
                    ["--log.format=json"]
                    if log_format == constants.LOG_FORMAT.json
                    else []
                ),
            },
        }
    )


def _default_chain(
    log_format=constants.LOG_FORMAT.json,
    op_node_image=constants.DEFAULT_IMAGES.get("op_node_image"),
):
    return _sort_dict_by_values(
        {
            "participants": {
                "sequencer1": _default_participant(log_format, op_node_image)
                | {"sequencer": True},
                "rpc1": _default_participant(log_format, op_node_image)
                | {"sequencer": "sequencer1"},
            },
            "batcher_params": _sort_dict_by_values(
                {
                    "image": constants.DEFAULT_IMAGES.get("op_batcher_image"),
                    "extra_params": [
                        "--data-availability-type=calldata",
                    ]
                    + (
                        ["--log.format=json"]
                        if log_format == constants.LOG_FORMAT.json
                        else []
                    ),
                }
            ),
            "proposer_params": _sort_dict_by_values(
                {
                    "image": constants.DEFAULT_IMAGES.get("op_proposer_image"),
                    # op-deployer v0.10.x deploys SUPER_PERMISSIONED as the respected game.
                    "game_type": 5,
                    "extra_params": (
                        ["--log.format=json"]
                        if log_format == constants.LOG_FORMAT.json
                        else []
                    ),
                }
            ),
            "network_params": _sort_dict_by_values(
                {
                    # The rollup chain ID
                    "network_id": 2151908,
                    # The rollup block time
                    "seconds_per_slot": 1,
                    # Hard fork activation times
                    "holocene_time_offset": 0,
                    "isthmus_time_offset": 0,
                    "jovian_time_offset": 0,
                    "karst_time_offset": 0,
                }
            ),
        }
    )


def _default_args(
    log_format=constants.LOG_FORMAT.json,
    op_node_image=constants.DEFAULT_IMAGES.get("op_node_image"),
):
    return _sort_dict_by_values(
        {
            "chains": {
                "001": _default_chain(log_format, op_node_image),
            },
            "op_contract_deployer_params": _sort_dict_by_values(
                {
                    "image": constants.DEFAULT_IMAGES.get("op_contract_deployer_image"),
                },
            ),
            "observability": _sort_dict_by_values(
                {
                    "enabled": False,
                }
            ),
        }
    )


DEFAULT_NON_NATIVE_ARGS = _sort_dict_by_values(
    {
        "source": "github.com/agglayer/optimism-package/main.star",  # Version pinned in kurtosis.yml
        "predeployed_contracts": True,
    }
)


def parse_args(plan, args, op_args):
    log_format = args.get("log_format")

    # OP Succinct cannot read the sync status of newer op-node releases, so its
    # deployments default to the newest compatible one. An image set explicitly
    # by the user still takes precedence.
    op_node_image = constants.DEFAULT_IMAGES.get("op_node_image")
    if args.get("deploy_op_succinct", False):
        op_node_image = constants.OP_SUCCINCT_OP_NODE_IMAGE
    default_op_args = _default_args(log_format, op_node_image)

    # Get L1 network configuration
    external_l1_network_params = _get_l1_config(plan, args)

    # Process optimism args
    if op_args == {}:
        op_args = dict(
            default_op_args | DEFAULT_NON_NATIVE_ARGS
        )  # create a mutable copy
        op_args["chains"] = _parse_chains(op_args["chains"], log_format, op_node_image)
        source = op_args.pop("source")
        predeployed_contracts = op_args.pop("predeployed_contracts")
        return _sort_dict_by_values(
            {
                "source": source,
                "predeployed_contracts": predeployed_contracts,
                "optimism_package": op_args,
                "external_l1_network_params": external_l1_network_params,
            }
        )

    op_args = dict(op_args)  # create a mutable copy
    for k, v in (default_op_args | DEFAULT_NON_NATIVE_ARGS).items():
        if k in op_args:
            if k != "chains" and type(v) == type({}):
                # Apply defaults
                for kk, vv in v.items():
                    op_args[k].setdefault(kk, vv)
                op_args[k] = _sort_dict_by_values(op_args[k])
        else:
            op_args[k] = v

    op_args["chains"] = _parse_chains(op_args["chains"], log_format, op_node_image)
    sorted_op_args = _sort_dict_by_values(op_args)

    # Extract meta fields
    source = sorted_op_args.pop("source")
    predeployed_contracts = sorted_op_args.pop("predeployed_contracts")

    # Sanity check
    op_sanity_check.sanity_check(plan, args, sorted_op_args, source)

    return _sort_dict_by_values(
        {
            "source": source,
            "predeployed_contracts": predeployed_contracts,
            "optimism_package": sorted_op_args,
            "external_l1_network_params": external_l1_network_params,
        }
    )


def _parse_chains(
    chains,
    log_format=constants.LOG_FORMAT.json,
    op_node_image=constants.DEFAULT_IMAGES.get("op_node_image"),
):
    default_op_chain = _default_chain(log_format, op_node_image)

    if len(chains.keys()) == 0:
        chain = {"001": default_op_chain}
        _configure_superroot_proposer("001", chain["001"])
        return chain

    chains_with_defaults = {}
    for k, v in chains.items():
        c = dict(v)  # create a mutable copy
        for kk, vv in default_op_chain.items():
            if kk in c:
                if kk == "participants":
                    c[kk] = _parse_participants(c[kk], log_format, op_node_image)
                else:
                    # Apply defaults
                    for kkk, vvv in default_op_chain[kk].items():
                        c[kk].setdefault(kkk, vvv)
                    c[kk] = _sort_dict_by_values(c[kk])
            else:
                c[kk] = vv
        _configure_superroot_proposer(k, c)
        chains_with_defaults[k] = c

    sorted_chains = {
        k: _sort_dict_by_values(v) for k, v in chains_with_defaults.items()
    }
    return sorted_chains


def _configure_superroot_proposer(chain_name, chain):
    proposer_params = dict(chain["proposer_params"])
    chain["proposer_params"] = proposer_params
    if (
        not proposer_params.get("enabled", True)
        or proposer_params.get("game_type") != 5
    ):
        return

    extra_params = list(proposer_params["extra_params"])
    proposer_params["extra_params"] = extra_params
    # optimism-package always appends --rollup-rpc before extra_params. op-proposer
    # v1.18 requires exactly one source for SUPER_PERMISSIONED proposals.
    extra_params.append("--rollup-rpc=")
    if any([param.startswith("--superroot-rpcs=") for param in extra_params]):
        return

    participants = chain["participants"]
    implicit_mode = not any(
        [participant.get("sequencer") != None for participant in participants.values()]
    )
    sequencer_names = [
        name
        for name, participant in participants.items()
        if participant.get("sequencer") == True or participant.get("sequencer") == name
    ]
    if len(sequencer_names) == 0 and implicit_mode:
        # optimism-package selects the first participant only when sequencer
        # configuration is fully implicit.
        sequencer_names = [participants.keys()[0]]

    superroot_rpcs = []
    for index, participant_name in enumerate(participants.keys()):
        if participant_name not in sequencer_names:
            continue
        participant = participants[participant_name]
        # optimism-package assigns op-cl service names in participant order.
        superroot_rpcs.append(
            "http://op-cl-{0}-{1}-{2}-{3}:8547".format(
                index + 1,
                participant["cl"]["type"],
                participant["el"]["type"],
                chain_name,
            )
        )
    extra_params.append("--superroot-rpcs=" + ",".join(superroot_rpcs))


def _parse_participants(
    participants,
    log_format=constants.LOG_FORMAT.json,
    op_node_image=constants.DEFAULT_IMAGES.get("op_node_image"),
):
    default_participant = _default_participant(log_format, op_node_image)

    if len(participants.keys()) == 0:
        default_chain = _default_chain(log_format, op_node_image)
        default_participants = default_chain.get("participants")
        return default_participants

    participants_with_defaults = {}
    for k, v in participants.items():
        p = dict(v)  # create a mutable copy
        for kk, vv in default_participant.items():
            if kk in p:
                # Deep merge for el/cl configs
                for kkk, vvv in default_participant[kk].items():
                    p[kk].setdefault(kkk, vvv)
                p[kk] = _sort_dict_by_values(p[kk])
            else:
                p[kk] = vv
        participants_with_defaults[k] = p

    # Emit sequencers first: they become op-{el,cl}-1, which L2_SEQUENCER_MAPPING and
    # the op e2e tests both target. Kurtosis sorts YAML mapping keys alphabetically, so
    # without this an args-file overriding participants would launch "rpc1" as node 1.
    # "sequencer" is True on a sequencer, and the sequencer's name on a follower.
    sequencers = [
        k for k, v in participants_with_defaults.items() if v.get("sequencer") == True
    ]
    followers = [k for k in participants_with_defaults if k not in sequencers]
    return {
        k: _sort_dict_by_values(participants_with_defaults[k])
        for k in sequencers + followers
    }


def _get_l1_config(plan, args):
    l1_chain_id = str(args.get("l1_chain_id", ""))
    l1_rpc_url = args.get("l1_rpc_url", "")
    l1_ws_url = args.get("l1_ws_url", "")
    l1_beacon_url = args.get("l1_beacon_url", "")

    # Derive private key from mnemonic
    l1_preallocated_mnemonic = args.get("l1_preallocated_mnemonic", "")
    private_key_result = plan.run_sh(
        description="Deriving the private key from the mnemonic",
        image=constants.TOOLBOX_IMAGE,
        run="cast wallet private-key --mnemonic \"{}\" | tr -d '\n'".format(
            l1_preallocated_mnemonic
        ),
    )
    private_key = private_key_result.output

    return {
        "network_id": l1_chain_id,
        "rpc_kind": "standard",
        "el_rpc_url": l1_rpc_url,
        "el_ws_url": l1_ws_url,
        "cl_rpc_url": l1_beacon_url,
        "priv_key": private_key,
    }
