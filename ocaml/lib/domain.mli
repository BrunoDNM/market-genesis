(** Bounded exact domain; no floating point enters matching. *)
val max_value : int
module type Integer = sig
  type t = private int
  val of_int : int -> (t, string) result
  val to_int : t -> int
end
module Price : Integer
module Quantity : Integer
module Timestamp : Integer
module Order_id : sig
  type t = private string
  val of_sequence : int -> t
  val to_string : t -> string
end
module Agent_id : sig
  type t = private string
  val of_string : string -> (t, string) result
  val to_string : t -> string
end
type side = Buy | Sell
val side_of_string : string -> (side, string) result
val side_to_string : side -> string
type order_state = New | Partially_filled | Filled | Canceled | Rejected
val state_to_string : order_state -> string
val is_active : order_state -> bool
