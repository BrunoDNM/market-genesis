let max_value = 2_147_483_647
module type Integer = sig
  type t = private int
  val of_int : int -> (t, string) result
  val to_int : t -> int
end
module Bounded (Minimum : sig val value : int end) : Integer = struct
  type t = int
  let of_int n =
    if n < Minimum.value || n > max_value then Error "invalid order domain" else Ok n
  let to_int n = n
end
module Price = Bounded (struct let value = 1 end)
module Quantity = Bounded (struct let value = 1 end)
module Timestamp = Bounded (struct let value = 0 end)
module Order_id = struct
  type t = string
  let of_sequence n = Printf.sprintf "O%08d" n
  let to_string s = s
end
module Agent_id = struct
  type t = string
  (* Python's public adapter performs Unicode strip before crossing the ABI. *)
  let of_string s =
    let s = String.trim s in
    if s = "" then Error "invalid order domain" else Ok s
  let to_string s = s
end
type side = Buy | Sell
let side_of_string = function
  | "buy" -> Ok Buy | "sell" -> Ok Sell | _ -> Error "invalid order domain"
let side_to_string = function Buy -> "buy" | Sell -> "sell"
type order_state = New | Partially_filled | Filled | Canceled | Rejected
let state_to_string = function
  | New -> "new" | Partially_filled -> "partially_filled" | Filled -> "filled"
  | Canceled -> "canceled" | Rejected -> "rejected"
let is_active = function New | Partially_filled -> true | _ -> false
