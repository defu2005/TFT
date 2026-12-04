use serde::{de, Deserialize, Deserializer};

const MAX_SAFE_INTEGER: u64 = 9_007_199_254_740_991;
type Count = Int<0, MAX_SAFE_INTEGER>;
type Positive = Int<1, MAX_SAFE_INTEGER>;

#[derive(Clone, Copy, Default)]
pub(crate) struct Int<const MIN: u64, const MAX: u64>(pub u64);

impl<'de, const MIN: u64, const MAX: u64> Deserialize<'de> for Int<MIN, MAX> {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        let value = f64::deserialize(deserializer)?;
        if value.fract() != 0.0 || value < MIN as f64 || value > MAX as f64 {
            return Err(de::Error::custom(format!(
                "expected integer in {MIN}..={MAX}"
            )));
        }
        Ok(Self(value as u64))
    }
}

#[derive(Clone, Copy, Default)]
pub(crate) struct Nonnegative(pub f64);

impl<'de> Deserialize<'de> for Nonnegative {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        let value = f64::deserialize(deserializer)?;
        if !value.is_finite() || value < 0.0 {
            return Err(de::Error::custom("expected finite nonnegative number"));
        }
        Ok(Self(value))
    }
}

// A missing optional field uses its default. An explicit null is allowed
// only for fields that the pinned MCP schema marks nullable.
fn present<'de, D: Deserializer<'de>, T: Deserialize<'de>>(
    deserializer: D,
) -> Result<Option<T>, D::Error> {
    T::deserialize(deserializer).map(Some)
}

fn nullable<'de, D: Deserializer<'de>, T: Deserialize<'de>>(
    deserializer: D,
) -> Result<Option<T>, D::Error> {
    Option::deserialize(deserializer)
}

#[derive(Default)]
pub(crate) enum Price {
    #[default]
    Tier,
    Unreadable,
    Displayed(i32),
}

impl<'de> Deserialize<'de> for Price {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        Ok(match Option::<Int<0, 999>>::deserialize(deserializer)? {
            Some(price) => Self::Displayed(price.0 as i32),
            None => Self::Unreadable,
        })
    }
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct ShopUnit {
    pub id: String,
    pub cost: Int<1, 5>,
    #[serde(default)]
    pub copies_owned: Count,
    #[serde(default)]
    pub priority: Nonnegative,
    #[serde(default, deserialize_with = "present")]
    pub pool_copies: Option<Count>,
    #[serde(default, deserialize_with = "present")]
    pub champs_at_cost: Option<Positive>,
    #[serde(default, deserialize_with = "present")]
    pub taken_by_others: Option<Count>,
    #[serde(default)]
    pub price: Price,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Target {
    #[serde(default, deserialize_with = "present")]
    pub id: Option<String>,
    pub cost: Int<1, 5>,
    pub copies_left: Count,
    pub priority: Nonnegative,
    #[serde(default, deserialize_with = "present")]
    pub champs_at_cost: Option<Positive>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct OwnedUnit {
    pub id: String,
    #[serde(default, deserialize_with = "present")]
    pub star: Option<Int<1, 3>>,
    #[serde(default, deserialize_with = "present")]
    pub priority: Option<Nonnegative>,
    #[serde(default, deserialize_with = "present")]
    pub sell_value: Option<Nonnegative>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct State {
    #[serde(deserialize_with = "nullable")]
    pub level: Option<Int<1, 11>>,
    #[serde(deserialize_with = "nullable")]
    pub gold: Option<Count>,
    pub hp: Nonnegative,
    pub stage: Positive,
    pub shop: Option<[Option<ShopUnit>; 5]>,
    pub target: Option<Target>,
    pub board: Option<Vec<Option<OwnedUnit>>>,
    pub bench: Option<Vec<Option<OwnedUnit>>>,
    #[serde(default)]
    pub free_rolls: Count,
    #[serde(default)]
    pub hud_gold_unknown: bool,
    #[serde(default)]
    pub hud_level_unknown: bool,
    #[serde(default, deserialize_with = "present")]
    pub shop_unknown_slots: Option<Vec<Int<0, 4>>>,
}

impl State {
    pub fn known_gold(&self) -> Option<i32> {
        self.gold
            .filter(|_| !self.hud_gold_unknown)
            .map(|n| n.0 as i32)
    }

    pub fn known_level(&self) -> Option<i32> {
        self.level
            .filter(|_| !self.hud_level_unknown)
            .map(|n| n.0 as i32)
    }

    pub fn urgent(&self) -> bool {
        // Equivalent to Node's hp | 0, including fractions and wraparound.
        (self.hp.0.trunc() % 4_294_967_296.0) as u32 as i32 <= 30
    }

    pub fn copies_on_board_and_bench(&self, id: &str) -> usize {
        self.board
            .iter()
            .chain(&self.bench)
            .flatten()
            .flatten()
            .filter(|unit| unit.id == id)
            .map(|unit| match unit.star.map(|n| n.0) {
                Some(3) => 9,
                Some(2) => 3,
                _ => 1,
            })
            .sum()
    }
}
