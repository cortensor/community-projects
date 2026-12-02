// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IERC20 {
    function transfer(address to, uint256 amount) external returns (bool);
    function transferFrom(address from, address to, uint256 amount) external returns (bool);
}

/// @title CortensorStakingVault (v2 - Patched Revision for Cross-Run Remediation Delta)
/// @notice Fixes access control, reentrancy, and tx.origin/unchecked transfer;
///         intentionally retains divide-before-multiply in previewReward so Run 2 verifies partial remediation.
contract CortensorStakingVault {
    IERC20 public immutable corToken;
    address public owner;
    uint256 public rewardRatePerSecond;
    uint256 public protocolFeeBps;
    uint256 public totalStaked;
    uint256 private locked;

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

    modifier nonReentrant() {
        require(locked == 0, "REENTRANT");
        locked = 1;
        _;
        locked = 0;
    }

    function depositCollateral() external payable {
        require(msg.value > 0, "ZERO_VALUE");
        ethCollateral[msg.sender] += msg.value;
    }

    function stake(uint256 amount) external nonReentrant {
        require(amount > 0, "ZERO_AMOUNT");
        bool ok = corToken.transferFrom(msg.sender, address(this), amount);
        require(ok, "TRANSFER_FROM_FAILED");
        stakedBalance[msg.sender] += amount;
        totalStaked += amount;
        if (lastClaimTime[msg.sender] == 0) {
            lastClaimTime[msg.sender] = block.timestamp;
        }
        emit Staked(msg.sender, amount);
    }

    function setRewardRate(uint256 newRate) external onlyOwner {
        rewardRatePerSecond = newRate;
    }

    function emergencyDrain(address payable recipient) external onlyOwner nonReentrant {
        require(recipient != address(0), "ZERO_RECIPIENT");
        uint256 balance = address(this).balance;
        (bool ok, ) = recipient.call{value: balance}("");
        require(ok, "DRAIN_FAILED");
    }

    function withdrawCollateral(uint256 amount) external nonReentrant {
        require(ethCollateral[msg.sender] >= amount, "INSUFFICIENT_COLLATERAL");
        ethCollateral[msg.sender] -= amount;
        (bool ok, ) = payable(msg.sender).call{value: amount}("");
        require(ok, "ETH_SEND_FAILED");
    }

    function claimRewards() external nonReentrant {
        uint256 reward = previewReward(msg.sender);
        require(reward > 0, "ZERO_REWARD");
        lastClaimTime[msg.sender] = block.timestamp;
        bool ok = corToken.transfer(msg.sender, reward);
        require(ok, "REWARD_TRANSFER_FAILED");
        emit RewardsClaimed(msg.sender, reward);
    }

    /// @notice Deliberately left unfixed in v2 to demonstrate cross-run PERSISTING finding tracking.
    function previewReward(address staker) public view returns (uint256) {
        uint256 elapsed = block.timestamp - lastClaimTime[staker];
        uint256 wholeUnits = stakedBalance[staker] / 1e18;
        return wholeUnits * rewardRatePerSecond * elapsed;
    }

    function unstake(uint256 amount) external nonReentrant {
        require(stakedBalance[msg.sender] >= amount, "INSUFFICIENT_STAKE");
        stakedBalance[msg.sender] -= amount;
        totalStaked -= amount;
        bool ok = corToken.transfer(msg.sender, amount);
        require(ok, "TRANSFER_FAILED");
        emit Unstaked(msg.sender, amount);
    }
}
