constants = import_module("./constants.star")
op_input_parser = import_module("./op_input_parser.star")


def test_sort_dict_by_values(plan):
    # Should sort dictionary by keys alphabetically
    unsorted_dict = {
        "zebra": 1,
        "alpha": 2,
        "beta": 3,
    }

    result = op_input_parser._sort_dict_by_values(unsorted_dict)
    keys = list(result.keys())

    expect.eq(keys[0], "alpha")
    expect.eq(keys[1], "beta")
    expect.eq(keys[2], "zebra")
    expect.eq(result.get("alpha"), 2)
    expect.eq(result.get("beta"), 3)
    expect.eq(result.get("zebra"), 1)


def test_parse_args_with_empty_args(plan):
    # Should return default args when no user args are provided
    user_args = {
        "deployment_suffix": "-001",
        "l2_chain_id": 2151908,
        "l1_seconds_per_slot": 2,
    }
    result = op_input_parser.parse_args(plan, user_args, {})
    optimism_package = result.get("optimism_package")

    # Check native fields
    chains = optimism_package.get("chains")
    expect.eq(len(chains.keys()), 1)
    chain1 = chains.get("001")

    participants = chain1.get("participants")
    expect.eq(len(participants.keys()), 2)
    node1 = participants.get("sequencer1")
    expect.eq(
        node1.get("el").get("image"),
        constants.DEFAULT_IMAGES.get("op_reth_image"),
    )
    expect.eq(
        node1.get("cl").get("image"),
        constants.DEFAULT_IMAGES.get("op_node_image"),
    )

    proposer_params = chain1.get("proposer_params")
    expect.eq(
        proposer_params.get("image"),
        constants.DEFAULT_IMAGES.get("op_proposer_image"),
    )
    expect.eq(proposer_params.get("game_type"), 5)
    expect.eq(
        proposer_params.get("extra_params"),
        [
            "--rollup-rpc=",
            "--superroot-rpcs=http://op-cl-1-op-node-op-reth-001:8547",
        ],
    )

    observability = optimism_package.get("observability")
    expect.eq(observability.get("enabled"), False)

    # Check meta (non-native) fields
    expect.eq(result.get("predeployed_contracts"), True)


def test_parse_args_without_chains_configures_superroot_proposer(plan):
    user_args = {
        "deployment_suffix": "-001",
        "l2_chain_id": 2151908,
        "l1_seconds_per_slot": 2,
    }
    result = op_input_parser.parse_args(
        plan, user_args, {"observability": {"enabled": True}}
    )
    proposer_params = (
        result.get("optimism_package").get("chains").get("001").get("proposer_params")
    )
    expect.eq(proposer_params.get("game_type"), 5)
    expect.eq(
        proposer_params.get("extra_params"),
        [
            "--rollup-rpc=",
            "--superroot-rpcs=http://op-cl-1-op-node-op-reth-001:8547",
        ],
    )


def test_parse_args_with_self_named_sequencer(plan):
    user_args = {
        "deployment_suffix": "-001",
        "l2_chain_id": 2151908,
        "l1_seconds_per_slot": 2,
    }
    user_op_args = {
        "chains": {
            "001": {
                "participants": {
                    "rpc1": {"sequencer": "sequencer1"},
                    "sequencer1": {"sequencer": "sequencer1"},
                },
            },
        },
    }
    result = op_input_parser.parse_args(plan, user_args, user_op_args)
    proposer_params = (
        result.get("optimism_package").get("chains").get("001").get("proposer_params")
    )
    expect.eq(
        proposer_params.get("extra_params"),
        [
            "--rollup-rpc=",
            "--superroot-rpcs=http://op-cl-2-op-node-op-reth-001:8547",
        ],
    )


def test_parse_args_with_user_overrides(plan):
    # Should correctly apply user overrides while preserving defaults
    user_args = {
        "deployment_suffix": "-001",
        "log_format": "json",
        "l2_chain_id": 2151908,
        "l1_seconds_per_slot": 2,
    }
    user_op_args = {
        # meta configuration - non-native fields
        "predeployed_contracts": False,
        # native configuration - optimism-package fields
        "chains": {
            "001": {
                "participants": {
                    "sequencer1": {
                        "cl": {
                            "image": "op-node:latest",
                        },
                    }
                },
                "proposer_params": {
                    "enabled": False,
                },
            },
            "002": {
                "participants": {
                    "sequencer1": {
                        "el": {
                            "image": "op-reth:latest",
                        },
                    },
                },
                "network_params": {
                    "seconds_per_slot": 12,
                },
            },
            "003": {
                "batcher_params": {
                    "image": "op-batcher:latest",
                },
            },
            "004": {},
        },
        "observability": {
            "enabled": False,
        },
    }

    result = op_input_parser.parse_args(plan, user_args, user_op_args)
    optimism_package = result.get("optimism_package")

    # Check chains structure
    chains = optimism_package.get("chains")
    expect.eq(len(chains.keys()), 4)

    ## Chain 1: Custom CL image, proposer disabled, defaults elsewhere
    chain1 = chains.get("001")
    participants1 = chain1.get("participants")
    expect.eq(len(participants1.keys()), 1)

    sequencer1 = participants1.get("sequencer1")
    proposer_params1 = chain1.get("proposer_params")
    batcher_params1 = chain1.get("batcher_params")
    network_params1 = chain1.get("network_params")
    # overrides
    expect.eq(sequencer1.get("cl").get("image"), "op-node:latest")
    expect.eq(
        sequencer1.get("cl").get("extra_params"),
        [
            "--rollup.l1-chain-config=/l1/genesis.json",
            "--l1.http-poll-interval=1s",
            "--log.format=json",
        ],
    )
    expect.eq(proposer_params1.get("enabled"), False)

    # defaults
    expect.eq(
        sequencer1.get("el").get("image"), constants.DEFAULT_IMAGES.get("op_reth_image")
    )
    expect.eq(
        proposer_params1.get("image"),
        constants.DEFAULT_IMAGES.get("op_proposer_image"),
    )
    expect.eq(
        batcher_params1.get("image"),
        constants.DEFAULT_IMAGES.get("op_batcher_image"),
    )
    expect.eq(network_params1.get("seconds_per_slot"), 1)

    ## Chain 2: Custom EL image, custom network params, defaults elsewhere
    chain2 = chains.get("002")
    participants2 = chain2.get("participants")
    expect.eq(len(participants2.keys()), 1)

    node2 = participants2.get("sequencer1")
    proposer_params2 = chain2.get("proposer_params")
    batcher_params2 = chain2.get("batcher_params")
    network_params2 = chain2.get("network_params")

    # overrides
    expect.eq(node2.get("el").get("image"), "op-reth:latest")
    expect.eq(network_params2.get("seconds_per_slot"), 12)

    # defaults
    expect.eq(
        node2.get("cl").get("image"), constants.DEFAULT_IMAGES.get("op_node_image")
    )
    expect.eq(
        proposer_params2.get("image"),
        constants.DEFAULT_IMAGES.get("op_proposer_image"),
    )
    expect.eq(
        batcher_params2.get("image"),
        constants.DEFAULT_IMAGES.get("op_batcher_image"),
    )

    ## Chain 3: Custom batcher params, defaults elsewhere
    chain3 = chains.get("003")
    participants3 = chain3.get("participants")
    expect.eq(len(participants3.keys()), 2)

    node3 = participants3.get("sequencer1")
    proposer_params3 = chain3.get("proposer_params")
    batcher_params3 = chain3.get("batcher_params")
    network_params3 = chain3.get("network_params")

    # overrides
    expect.eq(batcher_params3.get("image"), "op-batcher:latest")

    # defaults
    expect.eq(
        node3.get("el").get("image"), constants.DEFAULT_IMAGES.get("op_reth_image")
    )
    expect.eq(
        node3.get("cl").get("image"), constants.DEFAULT_IMAGES.get("op_node_image")
    )
    expect.eq(
        proposer_params3.get("image"),
        constants.DEFAULT_IMAGES.get("op_proposer_image"),
    )
    expect.eq(network_params3.get("seconds_per_slot"), 1)

    ## Chain 4: Empty config, all defaults
    chain4 = chains.get("004")
    expected_chain4 = op_input_parser._default_chain()
    expected_chain4["proposer_params"] = expected_chain4["proposer_params"] | {
        "extra_params": expected_chain4["proposer_params"]["extra_params"]
        + [
            "--rollup-rpc=",
            "--superroot-rpcs=http://op-cl-1-op-node-op-reth-004:8547",
        ]
    }
    expect.eq(chain4, expected_chain4)

    # Check op_contract_deployer_params defaults
    op_contract_deployer_params = optimism_package.get("op_contract_deployer_params")
    expect.eq(
        op_contract_deployer_params.get("image"),
        constants.DEFAULT_IMAGES.get("op_contract_deployer_image"),
    )

    # Check meta (non-native) fields
    # overrides
    expect.eq(result.get("predeployed_contracts"), False)
    # defaults
    expect.contains(
        result.get("source"),
        "github.com/agglayer/optimism-package",
    )

    # Check external_l1_network_params exists
    external_l1 = result.get("external_l1_network_params")
    expect.ne(external_l1, None)


def test_parse_args_with_op_succinct_defaults_to_compatible_op_node(plan):
    # Should default to the op-node release OP Succinct can read, when it is deployed
    user_args = {
        "deployment_suffix": "-001",
        "l2_chain_id": 2151908,
        "l1_seconds_per_slot": 2,
        "deploy_op_succinct": True,
    }

    # Empty op args
    result = op_input_parser.parse_args(plan, user_args, {})
    participants = (
        result.get("optimism_package").get("chains").get("001").get("participants")
    )
    for name in ["sequencer1", "rpc1"]:
        expect.eq(
            participants.get(name).get("cl").get("image"),
            constants.OP_SUCCINCT_OP_NODE_IMAGE,
        )

    # Partial op args: participants and chains that do not set an image get the
    # compatible one, an explicit image is kept
    user_op_args = {
        "chains": {
            "001": {
                "participants": {
                    "sequencer1": {
                        "sequencer": True,
                        "cl": {"image": "op-node:latest"},
                    },
                    "rpc1": {"sequencer": "sequencer1"},
                },
            },
            "002": {},
        },
    }
    result = op_input_parser.parse_args(plan, user_args, user_op_args)
    chains = result.get("optimism_package").get("chains")
    participants = chains.get("001").get("participants")
    expect.eq(participants.get("sequencer1").get("cl").get("image"), "op-node:latest")
    expect.eq(
        participants.get("rpc1").get("cl").get("image"),
        constants.OP_SUCCINCT_OP_NODE_IMAGE,
    )
    for name in ["sequencer1", "rpc1"]:
        expect.eq(
            chains.get("002").get("participants").get(name).get("cl").get("image"),
            constants.OP_SUCCINCT_OP_NODE_IMAGE,
        )


def test_parse_args_without_op_succinct_keeps_default_op_node(plan):
    # Should keep the default op-node image when OP Succinct is not deployed
    user_args = {
        "deployment_suffix": "-001",
        "l2_chain_id": 2151908,
        "l1_seconds_per_slot": 2,
        "deploy_op_succinct": False,
    }
    result = op_input_parser.parse_args(plan, user_args, {})
    participants = (
        result.get("optimism_package").get("chains").get("001").get("participants")
    )
    for name in ["sequencer1", "rpc1"]:
        expect.eq(
            participants.get(name).get("cl").get("image"),
            constants.DEFAULT_IMAGES.get("op_node_image"),
        )


def test_parse_chains_with_empty_chains(plan):
    # Should return default chain when empty dict is provided
    result = op_input_parser._parse_chains({})
    expect.eq(len(result.keys()), 1)
    expected_chain = op_input_parser._default_chain()
    expected_chain["proposer_params"] = expected_chain["proposer_params"] | {
        "extra_params": expected_chain["proposer_params"]["extra_params"]
        + [
            "--rollup-rpc=",
            "--superroot-rpcs=http://op-cl-1-op-node-op-reth-001:8547",
        ]
    }
    expect.eq(result.get("001"), expected_chain)


def test_parse_chains_with_partial_config(plan):
    # Should apply defaults to partially configured chains
    chains = {
        "001": {
            "network_params": {
                "seconds_per_slot": 5,
            },
        },
        "002": {
            "batcher_params": {
                "image": "custom-batcher:latest",
            },
        },
    }
    result = op_input_parser._parse_chains(chains)
    expect.eq(len(result.keys()), 2)

    # First chain should have custom network params but default everything else
    chain1 = result.get("001")
    expect.eq(chain1.get("network_params").get("seconds_per_slot"), 5)
    default_participants = op_input_parser._default_chain().get("participants")
    expect.eq(chain1.get("participants"), default_participants)

    # Second chain should have custom batcher but default everything else
    chain2 = result.get("002")
    expect.eq(chain2.get("batcher_params").get("image"), "custom-batcher:latest")
    expect.eq(chain2.get("participants"), default_participants)


def test_parse_participants_with_empty_participants(plan):
    # Should return default participant when empty dict is provided
    result = op_input_parser._parse_participants({})
    expect.eq(len(result.keys()), 2)
    expect.eq(
        result.get("sequencer1"),
        op_input_parser._default_participant() | {"sequencer": True},
    )
    expect.eq(
        result.get("rpc1"),
        op_input_parser._default_participant() | {"sequencer": "sequencer1"},
    )


def test_parse_participants_with_partial_config(plan):
    # Should apply defaults to partially configured participants
    participants = {
        "sequencer1": {
            "el": {
                "image": "custom-geth:latest",
            },
        },
        "rpc1": {
            "cl": {
                "image": "custom-node:latest",
            },
        },
    }

    result = op_input_parser._parse_participants(participants)
    expect.eq(len(result.keys()), 2)

    # First participant should have custom EL image but default CL image
    sequencer1 = result.get("sequencer1")
    expect.eq(sequencer1.get("el").get("image"), "custom-geth:latest")
    expect.eq(
        sequencer1.get("cl").get("image"), constants.DEFAULT_IMAGES.get("op_node_image")
    )

    # Second participant should have custom CL image but default everything else
    rpc1 = result.get("rpc1")
    expect.eq(rpc1.get("cl").get("image"), "custom-node:latest")
    expect.eq(
        rpc1.get("el").get("image"), constants.DEFAULT_IMAGES.get("op_reth_image")
    )


def test_parse_participants_orders_sequencers_first(plan):
    # Kurtosis hands over YAML mapping keys alphabetically, so "rpc1" arrives before
    # "sequencer1". The sequencer must still be emitted first: it becomes op-{el,cl}-1,
    # which L2_SEQUENCER_MAPPING and the op e2e tests both target.
    participants = {
        "rpc1": {
            "sequencer": "sequencer1",
        },
        "sequencer1": {
            "sequencer": True,
        },
    }

    result = op_input_parser._parse_participants(participants)
    expect.eq(result.keys()[0], "sequencer1")
    expect.eq(result.keys()[1], "rpc1")


def test_get_l1_config(plan):
    # Should properly extract and format L1 configuration
    user_args = {
        "l1_chain_id": "11155111",
        "l1_rpc_url": "http://localhost:8545",
        "l1_ws_url": "ws://localhost:8546",
        "l1_beacon_url": "http://localhost:5052",
        "l1_preallocated_mnemonic": "test test test test test test test test test test test junk",
    }

    result = op_input_parser._get_l1_config(plan, user_args)

    expect.eq(result.get("network_id"), "11155111")
    expect.eq(result.get("el_rpc_url"), "http://localhost:8545")
    expect.eq(result.get("el_ws_url"), "ws://localhost:8546")
    expect.eq(result.get("cl_rpc_url"), "http://localhost:5052")
    expect.eq(result.get("rpc_kind"), "standard")
