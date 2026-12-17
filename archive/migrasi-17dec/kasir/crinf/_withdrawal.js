$(document).ready(function(){

    var hasTokenSubmit = false;
    $('.withdraw-token-submit-button').click(function() {
        hasTokenSubmit = true
    })

    $('.request-for-token-submit').click(function() {
        hasTokenSubmit = false
    })

    function withdrawalContentByStep(step){
        if (step == 1){
            $(".withdrawal-token").val("") // clean token form

            // clean message div
            $(".withdraw-success-msg").html('')
            $(".withdraw-error-message").html('')
			$(".withdraw-common-error-msg-box-area").html('')

            $(".bakc-to-step1").css({'display': 'none'})
            $(".user-withdraw-form").find(".withdrawal-step-1").css({ display: 'block'})
            $(".user-withdraw-form").find(".withdrawal-step-2").css({ display: 'none'})
            $(".add-ammount-list").css({'display': 'block'})
            $(".withdrawal-step-1").css({'display': 'block'})

        }
        else if (step == 2){
            $(".bakc-to-step1").css({'display': 'block'})
            $(".user-withdraw-form").find(".withdrawal-step-1").css({ display: 'none'})
            $(".user-withdraw-form").find(".withdrawal-step-2").css({ display: 'block'})
            $(".add-ammount-list").css({'display': 'none'})
			$(".withdrawal-step-1").css({'display': 'none'})
        }
        else if(step == 3){
            $(".bakc-to-step1").css({'display': 'block'})
            $(".user-withdraw-form").find(".withdrawal-step-1").css({ display: 'none'})
            $(".user-withdraw-form").find(".withdrawal-step-2").css({ display: 'none'})
            $(".add-ammount-list").css({'display': 'none'})
			$(".withdrawal-step-1").css({'display': 'none'})
        }
    }

    withdrawalContentByStep(1)

    var lastWithdrawalCreateAt = ""
    var withDrawRequest = function(data){
        eSignBtnLoader(true)

        $.ajax({
            url: withdraw_url,
            method: 'POST',
            data: data,
            success: function(res){
                // loading stop 
                $(".withdraw-loading").css({'display': 'none'})

                // start esing loading
                eSignBtnLoader(false)
                // close e-sign modal 
                popUpModal(false)

                var msgContent = '';
                if(res.msg){
                    msgContent = "<div class=\"alert alert-success user-dashboard-message\" style='padding:10px;margin-left:0px!important;text-transform:initial!important;'>"+
                        "<a class=\"close user-dashboard-message-close\" data-dismiss=\"alert\" style='margin-top:10px;'>×</a>"+
                            res.msg+
                        "</div>"
                }

                $(".withdraw-success-msg").html(msgContent)
                $(".withdraw-error-message").html('')
				$(".withdraw-common-error-msg-box-area").html('')

                // go to step 2
                if(res.is_token_request){
                    withdrawalContentByStep(2)
                }

                // go to step 3
                if(res.is_token_request == false){
                    withdrawalContentByStep(3)
                    $(".withdrawal-token").val("") // clean token form

                    if (res.coin_type == 'BTC'){
                        $(".user-earning-coin1").html(res.user_crnt_balance+ ' BTC')
                        $(".btc-current-main-balance").html(res.current_main_balance)
                        $(".btc-current-earned-balance").html(res.current_withdrawable_balance)
                    }else if(res.coin_type == 'BCH'){
                        $(".user-earning-coin2").html(res.user_crnt_balance+ ' BCH')
                        $(".bch-current-main-balance").html(res.current_main_balance)
                        $(".bch-current-earned-balance").html(res.current_withdrawable_balance)
                    }else if(res.coin_type == 'DASH'){
                        $(".user-earning-coin3").html(res.user_crnt_balance+ ' DASH')
                        $(".dash-current-main-balance").html(res.current_main_balance)
                        $(".dash-current-earned-balance").html(res.current_withdrawable_balance)
                    }else if(res.coin_type == 'LTC'){
                        $(".user-earning-coin4").html(res.user_crnt_balance+ ' LTC')
                        $(".ltc-current-main-balance").html(res.current_main_balance)
                        $(".ltc-current-earned-balance").html(res.current_withdrawable_balance)
                    }else if(res.coin_type == 'PIVX'){
                        $(".user-earning-coin5").html(res.user_crnt_balance+ ' PIVX')
                        $(".dgb-current-main-balance").html(res.current_main_balance)
                        $(".pivx-current-earned-balance").html(res.current_withdrawable_balance)
                    }else if(res.coin_type == 'BTX'){
                        $(".user-earning-coin6").html(res.user_crnt_balance+ ' BTX')
                        $(".zec-current-main-balance").html(res.current_main_balance)
                        $(".btx-current-earned-balance").html(res.current_withdrawable_balance)
                    }else if(res.coin_type == 'DGB'){
                        $(".user-earning-coin7").html(res.user_crnt_balance+ ' DGB')
                        $(".doge-current-main-balance").html(res.current_main_balance)
                        $(".dgb-current-earned-balance").html(res.current_withdrawable_balance)
                    }else if(res.coin_type == 'ZEC'){
                        $(".user-earning-coin8").html(res.user_crnt_balance+ ' ZEC')
                        $(".trx-current-main-balance").html(res.current_main_balance)
                        $(".zec-current-earned-balance").html(res.current_withdrawable_balance)
                    }else if(res.coin_type == 'DOGE'){
                        $(".user-earning-coin9").html(res.user_crnt_balance+ ' DOGE')
                        $(".pivx-current-main-balance").html(res.current_main_balance)
                        $(".doge-current-earned-balance").html(res.current_withdrawable_balance)
                    }else if(res.coin_type == 'TRX'){
                        $(".user-earning-coin10").html(res.user_crnt_balance+ ' TRX')
                        $(".btx-current-main-balance").html(res.current_main_balance)
                        $(".trx-current-earned-balance").html(res.current_withdrawable_balance)
                    }

                    lastWithdrawalCreateAt = res.created_at

                    function withdrawal_fee(res) {
                        if (res.withdrawal_fee) {
                            return '<td>' + res.withdrawal_fee + " " + res.coin_type + '</td>';
                        } else {
                            return '<td>--</td>';
                        }
                    }

                    function withdrawal_amount(res) {
                        if (res.withdrawal_amount) {
                           return '<td>' + res.withdrawal_amount + " " + res.coin_type + '</td>';
                        } else {
                            return '<td>--</td>';
                        }
                    }

					function cancelButton(res){
						if(!['done', 'cancel'].includes(res.status)){
							return ('<button class="btn btn-primary btn-block cancel-withdraw-request" data-withdraw-id='+res.id+' data-amount='+res.amount+' data-withdraw-address ='+res.withdraw_address+' data-withdraw-method='+res.withdraw_method+ ' data-coin-type='+res.coin_type+'            data-created-at="" type="submit" name="submit" value="cancel_withdraw_request" >Cancel</button>')
						}
						return '--'
					}

					function withdrawalAddress(data){
						if (data.withdraw_address){
						  return "<a href='" + res.explorer_link + "' target='_blank' >" + data.withdraw_address + "</a>";
						}
						return "--"
					}

                    htmlValue = '<tr role="row" class="">'
								+'<td>'+ res.id +'</td>'
                                +'<td>'+ res.created_at +'</td>'
                                +'<td>'+ res.amount+ " "+ res.coin_type +'</td>'
                                +withdrawal_fee(res)
                                +withdrawal_amount(res)
                                +'<td>'+ res.price_that_time_in_usd +'</td>'
                                +'<td>'+ res.price_current_time_in_usd +'</td>'
                                +'<td>'+ res.withdraw_method_name +'</td>'
                                +'<td>'
                                +withdrawalAddress(res)
                                +'</td>'
                                +'<td>--</td>'
                                +'<td data-withdraw-id-for-status='+res.id+'><span style="background-color: #ffb938">'+res.status+'</span></td>'
                                +'<td>'+ res.processing_date +'</td>'         
                                +'<td>'
                                + cancelButton(res)
                                +'</td>'
                                '</tr>'
                    $("#example > tbody > tr:first").before(htmlValue)            
                }
            },

            error: function(err){
                // loading stop 
                $(".withdraw-loading").css({'display': 'none'})

                // start esing loading
                eSignBtnLoader(false)

                var errMsgContent = '';
                var tokenError = false;
                $.each(err.responseJSON, function(index, value){
                    if(index=="token_error"){
                        tokenError = true;
                    }
                })
                if(err.responseJSON && err.responseJSON.msg){
                    $.each(err.responseJSON.msg, function(index, value){
                        errMsgContent += "<div class=\"alert alert-danger user-dashboard-message\" style=\"padding: 10px;margin-left:0px!important\">"+
                            "<a class=\"close user-dashboard-message-close\" data-dismiss=\"alert\" style=\"margin-top: 10px\">×</a>"+
                            value +
                        "</div>"
                    })
                }

                if(tokenError){
                    $(".withdraw-token-error-message").html(errMsgContent)
                } else {
                    $(".withdraw-error-message").html(errMsgContent)
                }

				// For case of address error we have to show the error message in the 2nd step
				if(err.responseJSON && err.responseJSON.address_error && !tokenError){
					withdrawalContentByStep(3)
					$(".withdraw-common-error-msg-box-area").html(errMsgContent)
				}

                //   e-sign error
				if(err.responseJSON && err.responseJSON.e_sign_msg){
					eSignMsg(err.responseJSON.e_sign_msg)
				}

				// close e-sign modal
				if(err.responseJSON && !err.responseJSON.e_sign_msg){
					popUpModal(false)
				}
            }
        })
    }

    var withDrawalFormData;
    $("body").on('submit', '.user-withdraw-form', function(e){
        e.preventDefault()

        // clean message 
        $(".withdraw-success-msg").html('')
        $(".withdraw-error-message").html('')

        var $inputs = $('.user-withdraw-form :input');

        var data = {};
        $inputs.each(function() {
            data[this.name] = $(this).val();
        });

        var token = $(".withdrawal-token").val()
        data['token'] = token

        data['has_token_submit'] = hasTokenSubmit

        withDrawalFormData = data;

        if(hasTokenSubmit == false){
            
            amount = data.amount
            coin_type = getALPCoinType(data.withdraw_coin_type)
            withdraw_method = data.withdraw_method
			withdraw_address = data.withdraw_address.trim()

            if (coin_type && withdraw_address && withdraw_method == 'faucet_pay'){

                // title for esign 
                title = "<p>PLEASE CONFIRM THAT YOU WANT TO WITHDRAW "+ amount +" "+ coin_type + " TO FOLLOWING FAUCET PAY WALLET " + withdraw_address + "</p>"

                withdraw_method_type = 'Faucetpay'
            }
            else if(coin_type && withdraw_address && withdraw_method == 'manual'){

				
				var withdrawal_amount = parseFloat(amount) - parseFloat(getWithdrawalFees(coin_type))
                // title for esing 
				title = "<p>PLEASE CONFIRM THAT YOU WANT TO PROCESS THE FOLLOWING WITHDRAWAL REQUEST TO YOUR WALLET " + withdraw_address+"</p>"
							+ "<table class='borderless-table'>"+
							"<tr class='spaced-rows-table' >"+
							  "<td>REQUESTED AMOUNT</td>"+
							  "<td class='val'>" + "<span class='colon'>:</span>" + amount + " " + coin_type + "</td>"+
							"</tr>"+
							"<tr class='spaced-rows-table' >"+
							  "<td>WITHDRAWAL FEES</td>"+
							  "<td class='val'>" + "<span class='colon'>:</span>" + getWithdrawalFees(coin_type)+" "+ coin_type + "</td>"+
							"</tr>"+
							"<tr class='spaced-rows-table' >"+
							  "<td style='font-size: 15px;' >YOU WILL RECEIVE</td>"+
							  "<td style='font-size: 15px;' class='val'>" + "<span class='colon'>:</span>" + withdrawal_amount.toFixed(8) + " " + coin_type + "</td>"+
							"</tr>"+
						  "</table>"

                withdraw_method_type = 'Direct'
            }

            // if user not select address or amount
			// Minimum amount always should be greater than of withdrawal fee so no need to include withdrawal for validation of minimum amount
			var getMinWithValueFixed =  parseFloat($(".minimum-withdraw-amount").text()).toFixed(8)

            if(['', 'None', 'null', null, undefined].includes(withdraw_address, withdraw_method, coin_type) || amount == "0.00000000" || parseFloat(amount) < parseFloat(getMinWithValueFixed) ){

				if (amount == "0.00000000") {	// amount
					msg_cnt = "Your amount isn't set. Please add or select a valid amount."

					err_msg = "<div class=\"alert alert-danger user-dashboard-message\" style=\"padding: 10px; margin-left:0px!important\">"
								+ "<a class=\"close user-dashboard-message-close\" data-dismiss=\"alert\" style=\"margin-top: 10px\">×</a>"
								+ msg_cnt
							+ "</div>"

					$(".withdraw-error-message").append(err_msg)
				}
				 else if (parseFloat(amount) < parseFloat(getMinWithValueFixed)) {		// Minimum amount
					msg_cnt = "Please Enter Minimum Withdraw Amount " + getMinWithValueFixed + " " + coin_type + " (with withdrawal fee.)"

					err_msg = "<div class=\"alert alert-danger user-dashboard-message\" style=\"padding: 10px; margin-left:0px!important\">"
								+ "<a class=\"close user-dashboard-message-close\" data-dismiss=\"alert\" style=\"margin-top: 10px\">×</a>"
								+ msg_cnt
							+ "</div>"

					$(".withdraw-error-message").append(err_msg)
				}

				if (['', 'None', 'null', null, undefined].includes(withdraw_address, withdraw_method, coin_type) ){	// address

					if (['', 'None', 'null', null, undefined].includes(withdraw_address)){
						msg_cnt = "Your address isn't set. Please add or select a valid address."
					} else{
						msg_cnt = "Something went wrong. Please try again.. " + "Withdraw method: " + withdraw_method + " coin type: " + coin_type
					}

					if(['', 'None', 'null', null, undefined].includes(withdraw_method, coin_type) && !['', 'None', 'null', null, undefined].includes(withdraw_address)){
						msg_cnt = "Something went wrong. Please try again.. " + "Withdraw method: " + withdraw_method + " coin type: " + coin_type
					}

					err_msg = "<div class=\"alert alert-danger user-dashboard-message\" style=\"padding: 10px; margin-left:0px!important\">"
					+ "<a class=\"close user-dashboard-message-close\" data-dismiss=\"alert\" style=\"margin-top: 10px\">×</a>"
					+ msg_cnt
					+ "</div>"

					$(".withdraw-error-message").append(err_msg)
				}
            }
            else{
                // esign
                button_class = "esign-withdrawal-submit-btn"
                content = eSignContent(title, button_class)

                popUpModal(true, content)
            }
        }
        else{
            // loading start 
            $(".withdraw-loading").css({'display': 'inline-block'})

            withDrawRequest(data)
        }
        
    })  


    ////// submit esign
    $("body").on("click", ".esign-withdrawal-submit-btn", function(){
        password = $(this).parent().find(".esign-password").val()

        withDrawalFormData['password'] = password;
        withDrawRequest(withDrawalFormData)
    })

    $("body").on('click', '.bakc-to-step1', function(e){
        withdrawalContentByStep(1)
    })



    var cancelWithdrawRequestFormData = new FormData();
    var withdrawalCreateAt = ""
    $("body").on('click', '.cancel-withdraw-request', function(){
        withdrawalAmount = $(this).data("amount")
        withdrawalCoinType = $(this).data("coinType")
        withdrawalAddress = $(this).data("withdrawAddress")
        if($(this).data("createdAt") == ''){
           withdrawalCreateAt = lastWithdrawalCreateAt
        }else{
            withdrawalCreateAt = $(this).data("createdAt")
        }
        withdrawalId = $(this).data("withdrawId")
        cancelWithdrawRequestFormData = new FormData(); cancelWithdrawRequestFormData.set('withdrawId', withdrawalId);
        // esign
        title = "Are you sure you want to cancel your withdrawal request created at  "+ withdrawalCreateAt +" for "+ withdrawalAmount+ " " + withdrawalCoinType +" in the address "+ withdrawalAddress
        button_class = "esign-cancel-withdraw-request-btn"
        content = eSignContent(title, button_class)

        popUpModal(true, content)
    })


    $("body").on("click", ".esign-cancel-withdraw-request-btn", function(){
        password = $(this).parent().find(".esign-password").val()
        cancelWithdrawRequestFormData.set('password', password);
        cancelWithdrawRequestAjaxFun(cancelWithdrawRequestFormData)
    })


    function cancelWithdrawRequestAjaxFun(formData){ formData.set('csrfmiddlewaretoken', csrf_token);
        eSignBtnLoader(true)
        $.ajax({
            url: withdraw_request_cancel,
            method:'POST',
            cache: false,
            processData: false, // essential
            contentType: false, // essential, application/pdf doesn't work.
            data: formData,
            success: function(res){
                eSignBtnLoader(false)
                $(".e-sign-msg").html("<p>"+res.msg +"</p>")

                htmlstring = "<div class=\"alert alert-success\" style=\"padding: 4px;\"><strong><p class=\"login-error-text success-mes-text\" style=\"color:#5db530;text-transform:initial!important;\">"+res.msg +"</p></strong></div>"

                $("[data-withdraw-id="+withdrawalId+"]").remove()
                $("[data-withdraw-id-for-status="+withdrawalId+"]").html('<span style="background-color: #f75454">Canceled</span>')

                if (res.coin_type == '1'){
                    $(".user-earning-coin1").html(res.user_crnt_balance+ ' BTC')
                }else if(res.coin_type == '2'){
                    $(".user-earning-coin2").html(res.user_crnt_balance+ ' BCH')
                }else if(res.coin_type == '3'){
                    $(".user-earning-coin3").html(res.user_crnt_balance+ ' DASH')
                }else if(res.coin_type == '4'){
                    $(".user-earning-coin4").html(res.user_crnt_balance+ ' LTC')
                }else if(res.coin_type == '5'){
                    $(".user-earning-coin5").html(res.user_crnt_balance+ ' PIVX')
                }else if(res.coin_type == '6'){
                    $(".user-earning-coin6").html(res.user_crnt_balance+ ' BTX')
                }else if(res.coin_type == '7'){
                    $(".user-earning-coin7").html(res.user_crnt_balance+ ' DGB')
                }else if(res.coin_type == '8'){
                    $(".user-earning-coin8").html(res.user_crnt_balance+ ' ZEC')
                }else if(res.coin_type == '9'){
                    $(".user-earning-coin9").html(res.user_crnt_balance+ ' DOGE')
                }else if(res.coin_type == '10'){
                    $(".user-earning-coin10").html(res.user_crnt_balance+ ' TRX')
                }

                setTimeout(function(){ 
                    popUpModal(false)
                    $(".e-sign-msg").html(" ")
                }, 1400);                

            },
            error: function(res){
                eSignBtnLoader(false)

                //   e-sign error
                eSignMsg(res.responseJSON.e_sign_msg)

                // close e-sign modal
                if(!res.responseJSON.e_sign_msg){
                    popUpModal(false)
                }

              if(res.responseJSON.message){
                var htmlstring = "";

                for (i =0; i < res.responseJSON.message.length; i++){

                    htmlstring += "<div class=\"alert alert-danger\" style=\"padding: 4px;\"><strong><p class=\"login-error-text success-mes-text\" style=\"color:#5db530;text-transform:initial!important;\">"+res.responseJSON.message[i] +"</p></strong></div>"
                    
                }

                
              }

              $(window).scrollTop(0);

            }
        })
    }

	$(".min-withdraw-amount").keydown(function () {
		$(".withdraw-error-message").html("");
	})

    // It will replace all instances of the parameters, no matter how many times they are referenced
	String.prototype.fmt = function (hash) {
		var string = this,
			key;
		for (key in hash)
			string = string.replace(new RegExp("\\{" + key + "\\}", "gm"), hash[key]);
		return string;
	};

	var method = $(".withdraw-type > li > button.active-button").attr("method");
	var type = "faucetpay";
	var minimunWithdrawAmount = $(".minimum-withdraw-amount");
	$(".display-wallet-address").attr("currency-type", 1)
	$(".display-wallet-address").attr("method-type", "faucet_pay")
	$(".empty-column").css({'display': 'none'});

	getCurrencyList(type, method);

	// Withdrawal method type
	$(document).on("click", ".withdraw-type > li > button", function () {
		$(this)
			.parent()
			.each(function () {
				$(".withdraw-type > li > button").removeClass("active-button");
			});
		$(this).addClass("active-button");
		$(".withdraw-coin-type").val("");
		$(".withdraw-method").val("");
		$(".withdraw-address").val("");
		$(".withdraw-error-message").html("");
		type = $(this).attr("data-type");
		method = $(this).attr("method");
		$(".display-wallet-address").val("")
		$(".display-wallet-address").removeAttr("disabled")
		$(".display-wallet-address").attr("currency-type", 1)
		$(".display-wallet-address").attr("method-type", method)

		if (method == "faucet_pay") {
			minimunWithdrawAmount.text(minimum_bitcoin_withdraw_faucetpay + " BTC");
		} else {
			minimunWithdrawAmount.text(minimum_bitcoin_withdraw_manual + " BTC");
		}

		getCurrencyList(type, method);

		table = $(".wallet_table").DataTable();
		method = $(this).attr("method");
		selectedButton = ".currency-list-btns > li > button:first";
		currencyId = $(selectedButton).attr("id");
		explorerLink = $(selectedButton).attr("explorer-link");
		currencyName = $(selectedButton).text();

		if (method == "direct") {
			// Direct method

			getDirectMethodWalletList(table, currencyId, currencyName, explorerLink);
			handleWalletList();
		} else {
			// Faucet pay method

			getFaucetPayMethodWalletList(table, currencyId, currencyName);
			handleWalletList();
		}
	});

	// Handle wallet list by method and currency
	function handleWalletList() {
		$(document).on("click", ".currency-list-btns > li > button", function () {
			$(this)
				.parent()
				.each(function () {
					$(".currency-list-btns > li > button").removeClass("active-button");
				});
			$(this).addClass("active-button");
			table = $(".wallet_table").DataTable();
			currencyId = $(this).attr("id");
			explorerLink = $(this).attr("explorer-link");
			currencyName = $(this).text();
			method = $(".withdraw-type > li > button.active-button").attr("method");

			$(".withdraw-coin-type").val("");
			$(".withdraw-method").val("");
			$(".withdraw-address").val("");
			$(".display-wallet-address").val("");
			$(".withdraw-error-message").html("");
			$(".display-wallet-address").removeAttr("disabled")
			$(".display-wallet-address").attr("currency-type", currencyId)
			$(".display-wallet-address").attr("method-type", method)

			if (method == "direct") {
				getDirectMethodWalletList(table, currencyId, currencyName, explorerLink);
			} else getFaucetPayMethodWalletList(table, currencyId, currencyName);
		});
	}

	// Get currency list
	function getCurrencyList(type, method) {
		$(".withdraw-loader").removeClass("loader");

		$.ajax({
			url: currency_list_api_view + "?type=" + type,
			type: "GET",
			success: function (res) {
				$(".withdraw-loader").addClass("loader");
				var currency_dom = "";
				res.data.map(function (item, i) {
					currency_dom +=
						'<li class="my-0">' +
						'<button class="' +
						(i == 0 ? "active-button rounded" : "rounded") +
						'" id="' +
						item.id +
						'"explorer-link="' +
						item.explorer_link +
						'">' +
						item.name +
						"</button></li>";
					$(".currency-list-btns").html(currency_dom);
				});

				if (method && method == "faucet_pay" && currency_dom != "") {
					table = $(".wallet_table").DataTable();
					selectedButton = ".currency-list-btns > li > button:first";
					currencyId = $(selectedButton).attr("id");
					explorerLink = $(selectedButton).attr("explorer-link");
					currencyName = $(selectedButton).text();
					getFaucetPayMethodWalletList(table, currencyId, currencyName);
					handleWalletList();
				}
			},
			error: function () {
				$(".withdraw-loader").addClass("loader");
				alert("Something is wrong. Try again");
			},
		});
	}

	// Faucet pay method wallets
	function getFaucetPayMethodWalletList(table, currencyId, currencyName) {
		$(".withdraw-loader").removeClass("loader");
		$(".empty-column").css({'display': 'none'});

		$.ajax({
			url: faucet_pay_wallets_api_view,
			type: "GET",
			success: function (res) {
				$(".withdraw-loader").addClass("loader");
				table.rows().remove().draw();

				if (res.data == 0) {
					$(".withdraw-loader").addClass("loader");
					return;
				}

				res.data.map(function (item) {
					if (currencyName == item.name) {
						var address = item.address;

						if (!address){
							table.rows().remove().draw();
							return;
						}

						$(".withdraw-coin-type").val(currencyId);
						$(".withdraw-method").val(method);
						$(".withdraw-address").val(address);
						$(".display-wallet-address").val(address);
						$(".display-wallet-address").attr("disabled", "")
						$(".display-wallet-address").attr("currency-type", item.currency)
						$(".display-wallet-address").attr("method-type", method)

						table.row
							.add([
								currencyName,

								'<span class="d-flex justify-content-between align-items-center">'+
                                    '<a href="' + FAUCET_PAY_BALANCE_ACCOUNT_URL + address + '?offset=1' + '" target="_blank">' + address + '</a>'+
								'</span>',
								'<span>'+
									'<span class="copy-plaguing-input copy-to-clipboard-dashboard" type="text"> ' + address + ' </span>'+
									'<button class="btn edit-button-css m-0 copy-plaguing" type="button"> COPY </button>'+
								'</span>',
								"FAUCET PAY " + currencyName + " ADDRESS",
								'<span class="empty-column"></span>',
							])
							.draw(false);
						$(".empty-column").closest("td").css({'display': 'none'});
					}
				});
			},
			error: function () {
				$(".withdraw-loader").addClass("loader");
				table.rows().remove().draw();
				alert("Something is wrong. Try again");
			},
		});
	}

	// Direct method wallet list
	function getDirectMethodWalletList(table, currencyId, currencyName, explorerLink) {
		$(".withdraw-loader").removeClass("loader");
		$(".empty-column").css({'display': 'block'});

		$.ajax({
			url: wallet_list_api_view + "?currency=" + currencyId,
			type: "GET",
			success: function (res) {
				$(".withdraw-loader").addClass("loader");
				table.rows().remove().draw();
				if (res.data == 0) {
					$(".withdraw-loader").addClass("loader");
					return;
				}

				res.data.map(function (item) {
					var address = item.address;

					if (currencyName == "ZEC") {
						currencyName = "zcash"
					} else if (currencyName == "DOGE") {
                        currencyName = "dogecoin"
                    } else if (currencyName == "TRX"){
						currencyName = "#"
					}
					// e.g "https://www.blockchain.com/{currency_type}/{key}/{token}"
					var addressUrl = explorerLink.fmt({
						currency_type: currencyName.toLowerCase(),
						key: "address",
						token: address,
					});

					table.row
						.add([
							item.currency_value,
							'<span class="d-flex justify-content-between align-items-center">'+
								'<a class="text-wrap" target="_blank" href="' + addressUrl + '">' + address + '</a>'+
							'</span>',
							'<span>'+
								'<span class="copy-plaguing-input copy-to-clipboard-dashboard" type="text"> ' + address + ' </span>'+
								'<button class="btn edit-button-css m-0 copy-plaguing" type="button"> COPY </button>'+
							'</span>',
							item.name,
							'<span class="d-flex flex-wrap f-gap-10 justify-content-center select-wallet"><button class="btn btn-primary m-0 reactive" type="button" currency-id="' +
								currencyId +
								'" address="' +
								item.address +
								'" id="' +
								item.id +
								'" name="' +
								item.name +
								'"> SELECT </button></span>',
						])
						.draw(false);
				});
			},
			error: function () {
				$(".withdraw-loader").addClass("loader");
				table.rows().remove().draw();
				alert("Something is wrong. Try again");
			},
		});
	}

	// Add wallet by modal
	addWallet();

	function addWallet() {
		var type = "supported";
		getCurrencyList(type);

		// Supported and non-suppoted buttons functionality
		$(".currency-type > li > button").click(function () {
			$(this)
				.parent()
				.each(function () {
					$(".currency-type > li > button").removeClass("active-button");
				});
			$(this).addClass("active-button");
			type = $(this).attr("data");
			getCurrencyList(type);
		});

		// Currency list
		function getCurrencyList(type) {
			$(".wallet-loader").removeClass("loader");
			$.ajax({
				url: currency_list_api_view + "?type=" + type,
				type: "GET",
				success: function (res) {
					// Show currency for add wallet tab
					if (res.data.length == 0) {
						$(".set-currency").html('<option value=""> ...... </option>');
						$(".wallet-loader").addClass("loader");
						return;
					}

					var currency_dom = "";
					res.data.map(function (item) {
						currency_dom +=
							"<option value=" + item.id + "> " + item.name + " </option>";
						$(".set-currency").html(currency_dom);
					});

					$(".wallet-loader").addClass("loader");
				},
				error: function () {
					alert("Something is wrong. Try again");
					$(".wallet-loader").addClass("loader");
				},
			});
		}
	}

	//
	$(document).on("click", ".currency-list-btns > li > button", function () {
		var id = $(this).attr("id");
		var name = $(this).text();
		$(".withdraw-coin-type").val(id);
		$(".ammout-display-currency").html(name);
		if (method == "faucet_pay") {
			if (name == "BTC") {
				minimunWithdrawAmount.text(minimum_bitcoin_withdraw_faucetpay + " " + name);
			}
			if (name == "BCH") {
				minimunWithdrawAmount.text(minimum_bitcoin_cash_withdraw_faucetpay + " " + name);
			}
			if (name == "DASH") {
				minimunWithdrawAmount.text(minimum_dash_withdraw_faucetpay + " " + name);
			}
			if (name == "LTC") {
				minimunWithdrawAmount.text(minimum_litecoin_withdraw_faucetpay + " " + name);
			}
            if (name == "DGB") {
                minimunWithdrawAmount.text(minimum_dgb_withdraw_faucetpay + " " + name);
            }
            if (name == "ZEC") {
                minimunWithdrawAmount.text(minimum_zec_withdraw_faucetpay + " " + name);
            }
            if (name == "DOGE") {
                minimunWithdrawAmount.text(minimum_doge_withdraw_faucetpay + " " + name);
            }
            if (name == "TRX") {
                minimunWithdrawAmount.text(minimum_trx_withdraw_faucetpay + " " + name);
            }
		} else {
			if (name == "BTC") {
				minimunWithdrawAmount.text(minimum_bitcoin_withdraw_manual + " " + name);
			}
			if (name == "BCH") {
				minimunWithdrawAmount.text(minimum_bitcoin_cash_withdraw_manual + " " + name);
			}
			if (name == "DASH") {
				minimunWithdrawAmount.text(minimum_dash_withdraw_manual + " " + name);
			}
			if (name == "LTC") {
				minimunWithdrawAmount.text(minimum_litecoin_withdraw_manual + " " + name);
			}
            if (name == "PIVX") {
                minimunWithdrawAmount.text(minimum_pivx_withdraw_manual + " " + name);
            }
            if (name == "BTX") {
                minimunWithdrawAmount.text(minimum_btx_withdraw_manual + " " + name);
            }
            if (name == "DGB") {
                minimunWithdrawAmount.text(minimum_dgb_withdraw_manual + " " + name);
            }
            if (name == "ZEC") {
                minimunWithdrawAmount.text(minimum_zec_withdraw_manual + " " + name);
            }
            if (name == "DOGE") {
                minimunWithdrawAmount.text(minimum_doge_withdraw_manual + " " + name);
            }
            if (name == "TRX") {
                minimunWithdrawAmount.text(minimum_trx_withdraw_manual + " " + name);
            }
		}
	});

	// Select direct wallet for withdraw list
	$(document).on("click", ".select-wallet", function() {
		type = $(this).children().attr("currency-id");
		address = $(this).children().attr("address");
		if (method == "direct") {
			method = "manual";
		}
		$(".withdraw-coin-type").val(type);
		$(".withdraw-method").val(method);
		$(".withdraw-address").val(address);

		$(".display-wallet-address").val(address);
		$(".display-wallet-address").attr("currency-type", type)
		$(".display-wallet-address").attr("method-type", method)
	});

	$(".wallet-address-text-input").on("keyup", function(){

		$(".withdraw-coin-type").val($(this).attr("currency-type"));

		if (method == "direct") {
			method = "manual";
		}

		$(".withdraw-method").val(method);
		$(".withdraw-address").val($(this).val());
	})

	// Minimum withdraw amount validation
	$(document).on('change', '.min-withdraw-amount', function() {
		$(this).val(parseFloat($(this).val()).toFixed(8))
		var withdrawCoinType = $(".display-wallet-address").attr("currency-type")
		var withdrawMethodType = $(".display-wallet-address").attr("method-type")
		var minWithValue = ""
		if (withdrawMethodType == "faucet_pay") {
			if (withdrawCoinType == "1"){
				minWithValue = minimum_bitcoin_withdraw_faucetpay
			}
			else if (withdrawCoinType == "2") {
				minWithValue = minimum_bitcoin_cash_withdraw_faucetpay
			}
			else if (withdrawCoinType == "3") {
				minWithValue = minimum_dash_withdraw_faucetpay
			}
			else if (withdrawCoinType == "4") {
				minWithValue = minimum_litecoin_withdraw_faucetpay
			}
			else if (withdrawCoinType == "7") {
				minWithValue = minimum_dgb_withdraw_faucetpay
			}
			else if (withdrawCoinType == "8") {
				minWithValue = minimum_zec_withdraw_faucetpay
			}
			else if (withdrawCoinType == "9") {
				minWithValue = minimum_doge_withdraw_faucetpay
			}
			else if (withdrawCoinType == "10") {
				minWithValue = minimum_trx_withdraw_faucetpay
			}
		} else {
			if (withdrawCoinType == "1"){
				minWithValue = minimum_bitcoin_withdraw_manual
			}
			else if (withdrawCoinType == "2") {
				minWithValue = minimum_bitcoin_cash_withdraw_manual
			}
			else if (withdrawCoinType == "3") {
				minWithValue = minimum_dash_withdraw_manual
			}
			else if (withdrawCoinType == "4") {
				minWithValue = minimum_litecoin_withdraw_manual
			}
			else if (withdrawCoinType == "5") {
				minWithValue = minimum_pivx_withdraw_manual
			}
			else if (withdrawCoinType == "6") {
				minWithValue = minimum_btx_withdraw_manual
			}
			else if (withdrawCoinType == "7") {
				minWithValue = minimum_dgb_withdraw_manual
			}
			else if (withdrawCoinType == "8") {
				minWithValue = minimum_zec_withdraw_manual
			}
			else if (withdrawCoinType == "9") {
				minWithValue = minimum_doge_withdraw_manual
			}
			else if (withdrawCoinType == "10") {
				minWithValue = minimum_trx_withdraw_manual
			}
		}

		$(".minimum-withdraw-amount").text(minWithValue)
	});

})