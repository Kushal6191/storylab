// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @notice Sepolia marketplace for a single StoryLab publisher.
/// @dev The publisher checks the approved export off chain. Listings are immutable.
contract StoryMarketplace {
    uint256 private constant BASIS = 10_000;
    address public immutable publisher = msg.sender;

    struct Listing {
        uint256 price;
        address[] authors;
        uint256[] weights;
    }

    mapping(bytes32 => Listing) private listings;
    mapping(bytes32 => bytes32) public terms;
    mapping(bytes32 => mapping(bytes32 => bool)) public purchased;
    mapping(address => uint256) public claimable;

    event Listed(bytes32 indexed manifest, bytes32 digest, uint256 price);
    event Purchased(bytes32 indexed manifest, bytes32 indexed buyerKey, uint256 paid);
    event Withdrawn(address indexed author, uint256 amount);

    error Unauthorized();
    error InvalidListing();
    error InvalidPurchase();
    error WithdrawalFailed();

    function list(
        bytes32 manifest,
        uint256 price,
        address[] calldata authors,
        uint256[] calldata weights
    ) external {
        if (msg.sender != publisher) revert Unauthorized();
        uint256 n = authors.length;
        if (
            manifest == bytes32(0) || listings[manifest].price != 0 ||
            price == 0 || price > 1 ether || n == 0 || n > 4 || n != weights.length
        ) revert InvalidListing();

        // chain.edition_terms folds one padded ABI word per field in export order.
        bytes32 digest = sha256(abi.encode(price));
        uint256 total;
        for (uint256 i; i < n; ++i) {
            if (authors[i] == address(0) || authors[i] == address(this) ||
                weights[i] == 0 || weights[i] > BASIS) revert InvalidListing();
            for (uint256 j; j < i; ++j) {
                if (authors[j] == authors[i]) revert InvalidListing();
            }
            total += weights[i];
            digest = sha256(abi.encode(digest, authors[i], weights[i]));
        }
        if (total != BASIS) revert InvalidListing();

        Listing storage item = listings[manifest];
        item.price = price;
        item.authors = authors;
        item.weights = weights;
        terms[manifest] = digest;
        emit Listed(manifest, digest, price);
    }

    function purchase(bytes32 manifest, bytes32 buyerKey) external payable {
        Listing storage item = listings[manifest];
        if (
            item.price == 0 || msg.value != item.price || buyerKey == bytes32(0) ||
            purchased[manifest][buyerKey]
        ) revert InvalidPurchase();

        purchased[manifest][buyerKey] = true;
        uint256 remaining = msg.value;
        // Credit now, withdraw separately so one wallet cannot block the others.
        for (uint256 i; i < item.authors.length; ++i) {
            uint256 amount = msg.value * item.weights[i] / BASIS;
            claimable[item.authors[i]] += amount;
            remaining -= amount;
        }
        // Assign indivisible wei deterministically to the first credited author.
        claimable[item.authors[0]] += remaining;
        emit Purchased(manifest, buyerKey, msg.value);
    }

    function withdraw() external {
        uint256 amount = claimable[msg.sender];
        if (amount == 0) revert WithdrawalFailed();
        claimable[msg.sender] = 0;
        (bool sent,) = payable(msg.sender).call{value: amount}("");
        if (!sent) revert WithdrawalFailed();
        emit Withdrawn(msg.sender, amount);
    }
}
