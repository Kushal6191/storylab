// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {StoryMarketplace} from "../contracts/StoryMarketplace.sol";

interface Vm {
    function deal(address who, uint256 amount) external;
    function prank(address who) external;
    function expectRevert(bytes4 reason) external;
}

contract RejectPayment {
    function collect(StoryMarketplace market) external {
        market.withdraw();
    }
}

contract StoryMarketplaceTest {
    Vm private constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant BOOK = bytes32(uint256(1));
    bytes32 private constant KEY = bytes32(uint256(2));
    address private constant MINA = address(0xA11CE);
    address private constant THEO = address(0xB0B);
    StoryMarketplace private market;
    address[] private authors;
    uint256[] private weights;

    function setUp() public {
        vm.deal(address(this), 2 ether);
        market = new StoryMarketplace();
        authors.push(MINA);
        authors.push(THEO);
        weights.push(6000);
        weights.push(4000);
    }

    function testTermsAndPurchase() public {
        market.list(BOOK, 101, authors, weights);
        bytes32 digest = sha256(abi.encode(uint256(101)));
        digest = sha256(abi.encode(digest, MINA, uint256(6000)));
        digest = sha256(abi.encode(digest, THEO, uint256(4000)));
        require(market.terms(BOOK) == digest);
        require(!market.purchased(BOOK, KEY));
        market.purchase{value: 101}(BOOK, KEY);
        require(market.purchased(BOOK, KEY));
        require(market.claimable(MINA) == 61 && market.claimable(THEO) == 40);
        uint256 beforeBalance = MINA.balance;
        vm.prank(MINA);
        market.withdraw();
        require(MINA.balance == beforeBalance + 61 && market.claimable(MINA) == 0);
        vm.expectRevert(StoryMarketplace.WithdrawalFailed.selector);
        vm.prank(MINA);
        market.withdraw();
    }

    function testRejectsBadPurchases() public {
        vm.expectRevert(StoryMarketplace.InvalidPurchase.selector);
        market.purchase(BOOK, KEY);
        market.list(BOOK, 101, authors, weights);
        vm.expectRevert(StoryMarketplace.InvalidPurchase.selector);
        market.purchase{value: 100}(BOOK, KEY);
        vm.expectRevert(StoryMarketplace.InvalidPurchase.selector);
        market.purchase{value: 101}(BOOK, bytes32(0));
        market.purchase{value: 101}(BOOK, KEY);
        vm.expectRevert(StoryMarketplace.InvalidPurchase.selector);
        market.purchase{value: 101}(BOOK, KEY);
    }

    function testPublisherAndImmutableListing() public {
        vm.expectRevert(StoryMarketplace.Unauthorized.selector);
        vm.prank(THEO);
        market.list(BOOK, 101, authors, weights);
        market.list(BOOK, 101, authors, weights);
        vm.expectRevert(StoryMarketplace.InvalidListing.selector);
        market.list(BOOK, 101, authors, weights);
    }

    function testRejectsBadWeightsAndDuplicates() public {
        weights[1] = 3999;
        vm.expectRevert(StoryMarketplace.InvalidListing.selector);
        market.list(BOOK, 101, authors, weights);
        weights[1] = 4000;
        authors[1] = MINA;
        vm.expectRevert(StoryMarketplace.InvalidListing.selector);
        market.list(BOOK, 101, authors, weights);
    }

    function testBlockedRecipientCannotBlockPurchase() public {
        RejectPayment blocked = new RejectPayment();
        authors[1] = address(blocked);
        market.list(BOOK, 100, authors, weights);
        market.purchase{value: 100}(BOOK, KEY);
        vm.expectRevert(StoryMarketplace.WithdrawalFailed.selector);
        blocked.collect(market);
        require(market.claimable(address(blocked)) == 40);
        vm.prank(MINA);
        market.withdraw();
        require(address(market).balance == 40);
    }

    function testFuzzConservation(uint96 value, uint16 share) public {
        uint256 price = uint256(value) % 1 ether + 1;
        weights[0] = uint256(share) % 9999 + 1;
        weights[1] = 10000 - weights[0];
        market.list(BOOK, price, authors, weights);
        market.purchase{value: price}(BOOK, KEY);
        require(market.claimable(MINA) + market.claimable(THEO) == price);
    }
}
