// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IERC20 {
    function transfer(address to, uint256 amount) external returns (bool);
    function transferFrom(address from, address to, uint256 amount) external returns (bool);
}

/// @title CortensorStakingVault (v1 - Intentionally Vulnerable Demo Fixture)
/// @notice Minimal $COR staking and reward vault fixture for SolAuditMinion pre-triage demos.
contract CortensorStakingVault {
    IERC20 public immutable corToken;
    address public owner;
    uint256 public rewardRatePerSecond;
    uint256 public protocolFeeBps;
    uint256 public totalStaked;

    mapping(address => uint256) public stakedBalance;
    mapping(address => uint256) public lastClaimTime;
    mapping(address => uint256) public ethCollateral;

    event Staked(address indexed staker, uint256 amount);
    event Unstaked(address indexed staker, uint256 amount);
    event RewardsClaimed(address indexed staker, uint256 reward);

    constructor(address _corToken, uint256 _rewardRatePerSecond) {
        corToken = IERC20(_corToken);
        owner = msg.sender;
        rewardRatePerSecond = _rewardRatePerSecond;
        protocolFeeBps = 250;
    }

    modifier onlyOwner() {
        require(msg.sender == owner, "NOT_OWNER");
        _;
    }

    function depositCollateral() external payable {
        require(msg.value > 0, "ZERO_VALUE");
        ethCollateral[msg.sender] += msg.value;
    }

    function stake(uint256 amount) external {
        require(amount > 0, "ZERO_AMOUNT");
        corToken.transferFrom(msg.sender, address(this), amount);
        stakedBalance[msg.sender] += amount;
        totalStaked += amount;
        if (lastClaimTime[msg.sender] == 0) {
            lastClaimTime[msg.sender] = block.timestamp;
        }
        emit Staked(msg.sender, amount);
    }

    /// @notice VULN-01 (CRITICAL): Missing onlyOwner access control on admin parameter & emergency drain.
    function setRewardRate(uint256 newRate) external {
        rewardRatePerSecond = newRate;
    }

    function emergencyDrain(address payable recipient) external {
        uint256 balance = address(this).balance;
        (bool ok, ) = recipient.call{value: balance}("");
        require(ok, "DRAIN_FAILED");
    }

    /// @notice VULN-02 (HIGH): CEI violation / Reentrancy - external call before state update.
    function withdrawCollateral(uint256 amount) external {
        require(ethCollateral[msg.sender] >= amount, "INSUFFICIENT_COLLATERAL");
        (bool ok, ) = payable(msg.sender).call{value: amount}("");
        require(ok, "ETH_SEND_FAILED");
        ethCollateral[msg.sender] -= amount;
    }

    /// @notice VULN-03 (MEDIUM): Uses tx.origin for authorization and ignores ERC20 transfer return value.
    function claimRewards() external {
        require(tx.origin == msg.sender, "NO_CONTRACTS");
        uint256 reward = previewReward(msg.sender);
        require(reward > 0, "ZERO_REWARD");
        lastClaimTime[msg.sender] = block.timestamp;
        corToken.transfer(msg.sender, reward);
        emit RewardsClaimed(msg.sender, reward);
    }

    /// @notice VULN-04 (MEDIUM): Divide-before-multiply truncates rewards to 0 when stakedBalance < 1e18.
    function previewReward(address staker) public view returns (uint256) {
        uint256 elapsed = block.timestamp - lastClaimTime[staker];
        uint256 wholeUnits = stakedBalance[staker] / 1e18;
        return wholeUnits * rewardRatePerSecond * elapsed;
    }

    function unstake(uint256 amount) external {
        require(stakedBalance[msg.sender] >= amount, "INSUFFICIENT_STAKE");
        stakedBalance[msg.sender] -= amount;
        totalStaked -= amount;
        bool ok = corToken.transfer(msg.sender, amount);
        require(ok, "TRANSFER_FAILED");
        emit Unstaked(msg.sender, amount);
    }
}
